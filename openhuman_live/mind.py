"""LiveMindSession: thread-safe openHuman Sidecar mind wrapper for real-time voice hosts."""

from __future__ import annotations

import datetime as dt
import threading
import time
from pathlib import Path
from typing import Any

from openhuman.core.engine import OpenHumanEngine, PulseAction, PulseResult, TurnTrace
from openhuman.core.events import AmbientContext
from openhuman.core.llm import EventClassifier, LLMProvider
from openhuman.core.memory import Embedder, MemoryTier
from openhuman.instances import build_engine_from_config
from openhuman.plugins.llm import (
    DeterministicMockLLM,
    HeuristicEventClassifier,
    LLMEventClassifier,
    OpenAICompatibleEmbedder,
    OpenAICompatibleLLM,
)
from openhuman.plugins.memory import SQLiteMemoryStore
from openhuman.plugins.surfaces import VoiceSurface

from openhuman_live.config import LiveSettings

AVAILABLE_INSTANCES: list[dict[str, str]] = [
    {"id": "warm_companion", "label": "阿苏 · 熟人朋友", "default_voice": "Tina"},
    {"id": "workplace_twin", "label": "老林 · 研发同事", "default_voice": "Ethan"},
    {"id": "autonomous_agent", "label": "十五 · 内驱探索体", "default_voice": "Cherry"},
]


def _default_time_of_day() -> str:
    now = dt.datetime.now()
    hour = now.hour
    if 5 <= hour < 9:
        period = "清晨"
    elif 9 <= hour < 12:
        period = "上午"
    elif 12 <= hour < 14:
        period = "中午"
    elif 14 <= hour < 18:
        period = "下午"
    elif 18 <= hour < 22:
        period = "晚上"
    else:
        period = "深夜"
    weekday = "周末" if now.weekday() >= 5 else "工作日"
    return f"{weekday}{period} {now.strftime('%H:%M')}"


class LiveMindSession:
    """Runs an openHuman engine as a zero-hot-path-latency sidecar mind for live voice."""

    def __init__(
        self,
        settings: LiveSettings,
        *,
        instance_name: str | None = None,
        db_path: str | None = None,
        engine: OpenHumanEngine | None = None,
    ) -> None:
        self.settings = settings
        self.instance_name = instance_name or settings.instance
        self._lock = threading.Lock()
        self._last_wall_ts = time.monotonic()
        self._store: SQLiteMemoryStore | None = None
        self._last_trace: TurnTrace | None = None
        self._last_pulse: PulseResult | None = None

        if engine is not None:
            self.engine = engine
        else:
            self.engine = self._build_engine(self.instance_name, db_path or settings.db_path)

        # Always adapt the mounted surface to spoken-voice rules while preserving personal_life & warmth
        if self.engine.surface.name != "voice":
            self.engine.use(VoiceSurface.from_surface(self.engine.surface))

        if self.engine.ambient is None:
            self.engine.set_ambient(
                AmbientContext(
                    time_of_day=_default_time_of_day(),
                    current_activity="正开着实时语音和你随便聊",
                )
            )

    def _build_engine(self, instance_name: str, db_path: str) -> OpenHumanEngine:
        resolved_db = db_path
        if resolved_db != ":memory:":
            Path(resolved_db).parent.mkdir(parents=True, exist_ok=True)

        embedder: Embedder | None = None
        if self.settings.openhuman_embed_model and self.settings.openhuman_embed_api_key:
            embedder = OpenAICompatibleEmbedder(
                api_key=self.settings.openhuman_embed_api_key,
                base_url=self.settings.openhuman_embed_base_url or self.settings.openhuman_base_url,
                model=self.settings.openhuman_embed_model,
            )

        llm: LLMProvider = DeterministicMockLLM()
        classifier: EventClassifier = HeuristicEventClassifier()
        consolidation_llm: LLMProvider | None = None

        if (
            self.settings.openhuman_api_key
            and self.settings.openhuman_base_url
            and self.settings.openhuman_model
        ):
            llm = OpenAICompatibleLLM(
                api_key=self.settings.openhuman_api_key,
                base_url=self.settings.openhuman_base_url,
                model=self.settings.openhuman_model,
            )
            classifier = LLMEventClassifier(llm)
            consolidation_llm = llm

        self._store = SQLiteMemoryStore(resolved_db, embedder=embedder)
        persist = resolved_db != ":memory:"
        return build_engine_from_config(
            instance_name,
            llm=llm,
            classifier=classifier,
            memory_store=self._store,
            consolidation_llm=consolidation_llm,
            auto_persist=persist,
            auto_load=persist,
        )

    def _consume_wall_elapsed_hours(self) -> float:
        now = time.monotonic()
        elapsed = max(0.0, (now - self._last_wall_ts) / 3600.0)
        self._last_wall_ts = now
        return elapsed

    def _refresh_ambient_clock(self) -> AmbientContext:
        current = self.engine.ambient or AmbientContext()
        updated = current.model_copy(update={"time_of_day": _default_time_of_day()})
        self.engine.set_ambient(updated)
        return updated

    def set_ambient_activity(self, activity: str) -> dict[str, Any]:
        with self._lock:
            current = self._refresh_ambient_clock()
            self.engine.set_ambient(current.model_copy(update={"current_activity": activity.strip()}))
            if self.engine.auto_persist:
                self.engine.save()
            return self.telemetry()

    def render_instructions(self, query: str = "") -> str:
        with self._lock:
            ambient = self._refresh_ambient_clock()
            return self.engine.render_system_context(
                query=query,
                ambient=ambient,
                include_output_contract=False,
            )

    def observe_turn(
        self,
        user_text: str,
        assistant_text: str,
        *,
        elapsed_hours: float | None = None,
    ) -> tuple[TurnTrace, str, dict[str, Any]]:
        """Update openHuman cognitive state from a completed voice turn and render refreshed instructions."""
        with self._lock:
            dt_hours = self._consume_wall_elapsed_hours() if elapsed_hours is None else max(0.0, elapsed_hours)
            ambient = self._refresh_ambient_clock()
            trace = self.engine.observe(
                user_text,
                assistant_text,
                elapsed_hours=dt_hours,
                ambient=ambient,
            )
            self._last_trace = trace
            instructions = self.engine.render_system_context(ambient=ambient, include_output_contract=False)
            return trace, instructions, self._build_telemetry_unlocked()

    def trigger_pulse(self, elapsed_hours: float = 6.0) -> tuple[PulseResult, str, dict[str, Any]]:
        """Run an endogenous heartbeat without calling a separate text LLM (Sidecar mode)."""
        with self._lock:
            self._last_wall_ts = time.monotonic()
            ambient = self._refresh_ambient_clock()
            result = self.engine.pulse(elapsed_hours=elapsed_hours, ambient=ambient, generate=False)
            self._last_pulse = result
            instructions = self.engine.render_system_context(ambient=ambient, include_output_contract=False)
            return result, instructions, self._build_telemetry_unlocked()

    def trigger_sleep(self, elapsed_hours: float = 24.0) -> tuple[dict[str, Any], str, dict[str, Any]]:
        """Run offline memory consolidation and decay states naturally."""
        with self._lock:
            self._last_wall_ts = time.monotonic()
            report = self.engine.sleep_consolidate(elapsed_hours=elapsed_hours)
            ambient = self._refresh_ambient_clock()
            instructions = self.engine.render_system_context(ambient=ambient, include_output_contract=False)
            return report.model_dump(), instructions, self._build_telemetry_unlocked()

    def telemetry(self) -> dict[str, Any]:
        with self._lock:
            return self._build_telemetry_unlocked()

    def _build_telemetry_unlocked(self) -> dict[str, Any]:
        episodic = self.engine.memory_store.list_by_tier(self.engine.identity.id, MemoryTier.EPISODIC)
        semantic = self.engine.memory_store.list_by_tier(self.engine.identity.id, MemoryTier.SEMANTIC)
        core = self.engine.memory_store.get_core(self.engine.identity.id)

        last_trace_info: dict[str, Any] | None = None
        if self._last_trace is not None:
            t = self._last_trace
            last_trace_info = {
                "turn_index": t.turn_index,
                "event_type": t.event.event_type.value,
                "intensity": round(t.event.intensity, 2),
                "stance": t.directive.stance.value,
                "engagement": t.directive.engagement.value,
                "perception_lens": t.directive.perception_lens,
                "reasoning_mode": t.directive.reasoning_mode,
                "interest_matched": t.directive.interest_matched,
                "memory_shift": {
                    "defense_bias": round(t.directive.memory_shift.defense_bias, 2),
                    "trust_bias": round(t.directive.memory_shift.trust_bias, 2),
                    "summary": t.directive.memory_shift.summary,
                },
            }

        last_pulse_info: dict[str, Any] | None = None
        if self._last_pulse is not None:
            p = self._last_pulse
            last_pulse_info = {
                "action": p.action.value,
                "reason": p.reason,
                "drive": p.drive.drive_type if p.drive else None,
                "urgency": round(p.drive.urgency, 2) if p.drive else None,
                "initiated": p.action == PulseAction.INITIATE,
            }

        return {
            "instance_id": self.engine.identity.id,
            "name": self.engine.identity.name,
            "role": self.engine.identity.role,
            "surface": self.engine.surface.name,
            "plugins": self.engine.state_bus.plugin_names,
            "clock_hour": round(self.engine.clock_hour, 2),
            "turn_count": self.engine.turn_count,
            "ambient": self.engine.ambient.model_dump() if self.engine.ambient else None,
            "state": self.engine.state_bus.snapshot(),
            "last_trace": last_trace_info,
            "last_pulse": last_pulse_info,
            "memories": {
                "core_count": len(core),
                "episodic_count": len(episodic),
                "semantic_count": len(semantic),
                "recent_episodic": [m.content for m in episodic[-5:]],
                "recent_semantic": [m.content for m in semantic[-5:]],
            },
        }

    def close(self) -> None:
        with self._lock:
            if self.engine.auto_persist:
                self.engine.save()
            if self._store is not None:
                self._store.close()
                self._store = None
