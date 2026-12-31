"""LiveMindSession (V0.4): thread-safe openHuman Core V0.4 Sidecar wrapper for real-time voice hosts.

Strictly aligned with openHuman AGENTS.md & Theory PRD V1.3:
- Loads authentic digital embryo seeds (embryo_calm / embryo_sharp / autonomous_agent), zero meatspace scripts;
- Mounts VoiceSurface + explicit D5 connected_channels=["contact_message", "audio_stream"];
- Optionally mounts local jailed SandboxNotebookAffordance when habitat_root is configured;
- Full multi-entity entity_id isolation + real wall-clock D1 suspension-gap detection on reconnect;
- Exposes complete V0.4 telemetry (dual clock, metabolic quotas, 5D milieu, 3D affect, 5D relational graph &
  disclosure tier, emergent interests, scarce commitments, active/cold-archived/L1 memories, and local audit_logs).
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from pathlib import Path
from typing import Any

from openhuman.core.appraisal import EventAppraiser
from openhuman.core.engine import AutonomousIntent, OpenHumanEngine, PulseResult, TurnTrace
from openhuman.core.events import DigitalContext
from openhuman.core.llm import LLMProvider
from openhuman.core.memory import Embedder, MemoryTier
from openhuman.instances import build_engine_from_config
from openhuman.plugins.affordances import SandboxNotebookAffordance
from openhuman.plugins.llm import (
    DeterministicMockLLM,
    HeuristicAppraiser,
    LLMAppraiser,
    OpenAICompatibleEmbedder,
    OpenAICompatibleLLM,
)
from openhuman.plugins.memory import SQLiteMemoryStore
from openhuman.plugins.states.relational_graph import RelationalGraphPlugin
from openhuman.plugins.surfaces import VoiceSurface

from openhuman_live.config import LiveSettings

AVAILABLE_INSTANCES: list[dict[str, str]] = [
    {"id": "embryo_calm", "label": "清和 · 沉稳数字胚胎", "default_voice": "Tina"},
    {"id": "embryo_sharp", "label": "凛 · 高自主敏感胚胎", "default_voice": "Ethan"},
    {"id": "autonomous_agent", "label": "十五 · 自主探索胚胎", "default_voice": "Cherry"},
]

VOICE_CONNECTED_CHANNELS: list[str] = ["contact_message", "audio_stream"]


def _default_wall_time_label() -> str:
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
    """Runs an openHuman V0.4 engine as a zero-hot-path-latency sidecar mind for full-duplex live voice."""

    def __init__(
        self,
        settings: LiveSettings,
        *,
        instance_name: str | None = None,
        entity_id: str | None = None,
        db_path: str | None = None,
        habitat_root: str | None = None,
        current_wall_timestamp: float | None = None,
        engine: OpenHumanEngine | None = None,
    ) -> None:
        self.settings = settings
        self.instance_name = (instance_name or settings.instance or "embryo_calm").strip()
        self.entity_id = (entity_id or settings.entity_id or "contact_earth").strip() or "contact_earth"
        self.habitat_root = (habitat_root if habitat_root is not None else settings.habitat_root).strip()
        self._lock = threading.Lock()
        self._last_wall_ts = time.monotonic()
        self._store: SQLiteMemoryStore | None = None
        self._notebook: SandboxNotebookAffordance | None = None
        self._last_trace: TurnTrace | None = None
        self._last_pulse: PulseResult | None = None
        self.reconnect_suspension_gap_hours: float = 0.0

        if engine is not None:
            self.engine = engine
        else:
            self.engine = self._build_engine(
                self.instance_name,
                db_path or settings.db_path,
                current_wall_timestamp=current_wall_timestamp,
            )

        # Mount pure spoken VoiceSurface (zero meatspace scripts)
        if self.engine.surface.name != "voice":
            self.engine.use(VoiceSurface.from_surface(self.engine.surface))

        # Optionally mount local jailed SandboxNotebookAffordance for private CREATE notes
        if self.habitat_root and self.engine.cerebellar_relay.get("sandbox_notebook") is None:
            self._notebook = SandboxNotebookAffordance(self.habitat_root)
            self.engine.use(self._notebook)
        else:
            existing_nb = self.engine.cerebellar_relay.get("sandbox_notebook")
            if isinstance(existing_nb, SandboxNotebookAffordance):
                self._notebook = existing_nb

        # Law D5 Explicit Umwelt Honesty: declare ONLY genuinely connected live voice channels
        self.engine.identity.connected_channels = list(VOICE_CONNECTED_CHANNELS)

        if self.engine.digital_context is None:
            self.engine.set_digital_context(
                DigitalContext(
                    wall_time_label=_default_wall_time_label(),
                    active_focus="实时全双工语音通道在线",
                )
            )

    def _build_engine(
        self,
        instance_name: str,
        db_path: str,
        *,
        current_wall_timestamp: float | None = None,
    ) -> OpenHumanEngine:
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
        appraiser: EventAppraiser = HeuristicAppraiser()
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
            appraiser_model = self.settings.openhuman_appraiser_model or self.settings.openhuman_model
            appraiser_llm = (
                llm
                if appraiser_model == self.settings.openhuman_model
                else OpenAICompatibleLLM(
                    api_key=self.settings.openhuman_api_key,
                    base_url=self.settings.openhuman_base_url,
                    model=appraiser_model,
                )
            )
            appraiser = LLMAppraiser(appraiser_llm)
            consolidation_llm = llm

        self._store = SQLiteMemoryStore(resolved_db, embedder=embedder)
        persist = resolved_db != ":memory:"
        engine = build_engine_from_config(
            instance_name,
            llm=llm,
            appraiser=appraiser,
            memory_store=self._store,
            consolidation_llm=consolidation_llm,
            auto_persist=persist,
            auto_load=False,
        )
        if persist:
            loaded = engine.load(
                detect_suspension_gap=True,
                current_wall_timestamp=current_wall_timestamp,
            )
            if loaded:
                self.reconnect_suspension_gap_hours = round(engine.clock.last_suspension_gap_hours, 4)
        return engine

    def _consume_wall_elapsed_hours(self) -> float:
        now = time.monotonic()
        elapsed = max(0.0, (now - self._last_wall_ts) / 3600.0)
        self._last_wall_ts = now
        return elapsed

    def _refresh_digital_clock(self) -> DigitalContext:
        current = self.engine.digital_context or DigitalContext()
        updated = current.model_copy(update={"wall_time_label": _default_wall_time_label()})
        self.engine.set_digital_context(updated)
        return updated

    def set_entity_id(self, new_entity_id: str) -> tuple[str, dict[str, Any]]:
        """Switch active cross-world contact entity_id cleanly with full relational & memory isolation."""
        clean = new_entity_id.strip() or "contact_earth"
        with self._lock:
            self.entity_id = clean
            ctx = self._refresh_digital_clock()
            instructions = self.engine.render_system_context(
                entity_id=self.entity_id,
                ambient=ctx,
                include_output_contract=False,
            )
            return instructions, self._build_telemetry_unlocked()

    def set_digital_focus(self, active_focus: str) -> tuple[str, dict[str, Any]]:
        """Update grounded digital-world active_focus (strictly non-meatspace facts)."""
        with self._lock:
            current = self._refresh_digital_clock()
            updated = current.model_copy(update={"active_focus": active_focus.strip()})
            self.engine.set_digital_context(updated)
            if self.engine.auto_persist:
                self.engine.save()
            instructions = self.engine.render_system_context(
                entity_id=self.entity_id,
                ambient=updated,
                include_output_contract=False,
            )
            return instructions, self._build_telemetry_unlocked()

    def render_instructions(self, query: str = "") -> str:
        with self._lock:
            ctx = self._refresh_digital_clock()
            return self.engine.render_system_context(
                entity_id=self.entity_id,
                query=query,
                ambient=ctx,
                include_output_contract=False,
            )

    def observe_turn(
        self,
        user_text: str,
        assistant_text: str,
        *,
        entity_id: str | None = None,
        elapsed_hours: float | None = None,
    ) -> tuple[TurnTrace, str, dict[str, Any]]:
        """Update openHuman V0.4 cognitive state from a completed voice turn and render refreshed instructions."""
        with self._lock:
            active_eid = (entity_id.strip() if entity_id else self.entity_id) or "contact_earth"
            self.entity_id = active_eid
            dt_hours = self._consume_wall_elapsed_hours() if elapsed_hours is None else max(0.0, elapsed_hours)
            ctx = self._refresh_digital_clock()
            trace = self.engine.observe(
                user_text,
                assistant_text,
                entity_id=active_eid,
                elapsed_hours=dt_hours,
                ambient=ctx,
                provenance="live_voice_transcript",
            )
            self._last_trace = trace
            instructions = self.engine.render_system_context(
                entity_id=active_eid,
                ambient=ctx,
                include_output_contract=False,
            )
            return trace, instructions, self._build_telemetry_unlocked()

    def trigger_pulse(
        self,
        elapsed_hours: float = 8.0,
        *,
        execute_affordance: bool = True,
    ) -> tuple[PulseResult, str, dict[str, Any]]:
        """Run an endogenous V0.4 heartbeat without calling a separate text LLM (Sidecar mode)."""
        with self._lock:
            self._last_wall_ts = time.monotonic()
            ctx = self._refresh_digital_clock()
            result = self.engine.pulse(
                elapsed_hours=elapsed_hours,
                ambient=ctx,
                generate=False,
                execute_affordance=execute_affordance,
            )
            self._last_pulse = result
            instructions = self.engine.render_system_context(
                entity_id=self.entity_id,
                ambient=ctx,
                include_output_contract=False,
            )
            return result, instructions, self._build_telemetry_unlocked()

    def trigger_sleep(self, elapsed_hours: float = 24.0) -> tuple[dict[str, Any], str, dict[str, Any]]:
        """Run V0.4 offline sleep consolidation (cold archiving, L1 narrative, interest fade & slow plasticity)."""
        with self._lock:
            self._last_wall_ts = time.monotonic()
            report = self.engine.sleep_consolidate(elapsed_hours=elapsed_hours)
            ctx = self._refresh_digital_clock()
            instructions = self.engine.render_system_context(
                entity_id=self.entity_id,
                ambient=ctx,
                include_output_contract=False,
            )
            return report.model_dump(), instructions, self._build_telemetry_unlocked()

    def telemetry(self) -> dict[str, Any]:
        with self._lock:
            return self._build_telemetry_unlocked()

    def _build_telemetry_unlocked(self) -> dict[str, Any]:
        active_episodic = self.engine.memory_store.list_by_tier(
            self.engine.identity.id,
            MemoryTier.EPISODIC,
            include_archived=False,
        )
        all_episodic = self.engine.memory_store.list_by_tier(
            self.engine.identity.id,
            MemoryTier.EPISODIC,
            include_archived=True,
        )
        archived_episodic = [m for m in all_episodic if m.archived]
        semantic = self.engine.memory_store.list_by_tier(
            self.engine.identity.id,
            MemoryTier.SEMANTIC,
            include_archived=False,
        )
        core = self.engine.memory_store.get_core(self.engine.identity.id)

        state_snap = self.engine.state_bus.snapshot()
        affect_snap = state_snap.get("affect", {})
        vit_snap = state_snap.get("vitality_drive", {})

        rel_plugin = self.engine.state_bus.get("relational_graph")
        current_relation: dict[str, Any] = {
            "entity_id": self.entity_id,
            "familiarity": 0.0,
            "trust": 0.35,
            "resonance": 0.0,
            "tension": 0.0,
            "context_sync": 0.0,
            "disclosure_score": 0.0,
            "disclosure_tier": "surface",
            "interaction_count": 0,
            "unanswered_contacts": self.engine._unanswered_contacts_by_entity.get(self.entity_id, 0),
        }
        known_entities: list[str] = []
        if isinstance(rel_plugin, RelationalGraphPlugin):
            known_entities = rel_plugin.entity_ids()
            node = rel_plugin.get_node(self.entity_id)
            if node is not None:
                current_relation.update(
                    {
                        "familiarity": round(node.familiarity, 4),
                        "trust": round(node.trust, 4),
                        "resonance": round(node.resonance, 4),
                        "tension": round(node.tension, 4),
                        "context_sync": round(node.context_sync, 4),
                        "disclosure_score": node.disclosure_score(),
                        "disclosure_tier": node.disclosure_tier().value,
                        "interaction_count": node.interaction_count,
                    }
                )

        last_trace_info: dict[str, Any] | None = None
        if self._last_trace is not None:
            t = self._last_trace
            last_trace_info = {
                "turn_index": t.turn_index,
                "event_seq": t.event_seq,
                "entity_id": t.entity_id,
                "stance": t.directive.stance.value,
                "engagement": t.directive.engagement.value,
                "disclosure_tier": t.directive.disclosure_tier.value,
                "disclosure_score": round(t.directive.disclosure_score, 2),
                "perception_lens": t.directive.perception_lens,
                "reasoning_mode": t.directive.reasoning_mode,
                "appraisal": {
                    "relevance": round(t.appraisal.relevance, 2),
                    "congruence": round(t.appraisal.congruence, 2),
                    "autonomy_threat": round(t.appraisal.autonomy_threat, 2),
                    "learning_progress": round(t.appraisal.learning_progress, 2),
                },
                "memory_shift": {
                    "defense_bias": round(t.directive.memory_shift.defense_bias, 2),
                    "trust_bias": round(t.directive.memory_shift.trust_bias, 2),
                    "summary": t.directive.memory_shift.summary,
                },
                "reappraisal_triggered": t.reappraisal is not None,
                "immune_blocked": bool(t.immune_check and t.immune_check.blocked),
                "resurfaced_count": len(t.resurfaced_memory_ids),
                "reconsolidated_count": len(t.reconsolidations),
                "immune_interventions": [cat for iv in t.immune_interventions for cat in iv.categories],
            }

        last_pulse_info: dict[str, Any] | None = None
        if self._last_pulse is not None:
            p = self._last_pulse
            last_pulse_info = {
                "action": p.action.value,
                "reason": p.reason,
                "drive": p.drive.drive_type if p.drive else None,
                "urgency": round(p.drive.urgency, 2) if p.drive else None,
                "target_entity_id": p.target_entity_id,
                "contact_initiated": p.action == AutonomousIntent.CONTACT,
                "ambivalence": p.ambivalence.model_dump() if p.ambivalence else None,
                "affordance_summary": p.affordance_outcome.summary if p.affordance_outcome else None,
                "metabolic_capped": p.metabolic_capped,
            }

        # Recent local audit logs (Physics Law 4 full observability)
        recent_audits: list[dict[str, Any]] = []
        list_audits_fn = getattr(self.engine.memory_store, "list_audits", None)
        if callable(list_audits_fn):
            db_audits = list_audits_fn(lineage_id=self.engine.identity.lineage_id, limit=50)
            source_audits = db_audits[-8:]
        else:
            source_audits = self.engine.audit_trail[-8:]
        for rec in reversed(source_audits):
            recent_audits.append(
                {
                    "event_seq": rec.event_seq,
                    "lived_hours": round(rec.lived_hours, 2),
                    "category": rec.category,
                    "entity_id": rec.entity_id,
                    "summary": rec.summary,
                }
            )

        metabolic_snap = self.engine.metabolic.snapshot(self.engine.clock.wall_hours_elapsed)
        limits = self.engine.metabolic.limits
        habitat_notes = (
            [p.name for p in self._notebook.list_notes(self.engine.identity.lineage_id)]
            if self._notebook is not None
            else []
        )

        interest_nodes = [
            {
                "topic": node.topic,
                "affinity": round(node.affinity, 2),
                "exposure_count": node.exposure_count,
                "status": node.status,
            }
            for node in sorted(
                self.engine.interest_graph.nodes.values(),
                key=lambda n: (n.status == "active", n.affinity),
                reverse=True,
            )[:8]
        ]

        active_commitments = [
            {
                "id": c.id,
                "topic": c.topic,
                "kind": c.kind,
                "invested_steps": c.invested_steps,
                "inertia_bonus": c.inertia_bonus,
                "priority": c.priority,
            }
            for c in self.engine.commitment_queue.active
        ]

        return {
            "schema_version": "0.4.0",
            "instance_id": self.engine.identity.id,
            "lineage_id": self.engine.identity.lineage_id,
            "name": self.engine.identity.name,
            "essence": self.engine.identity.essence,
            "entity_id": self.entity_id,
            "known_entities": known_entities,
            "surface": self.engine.surface.name,
            "connected_channels": list(self.engine.identity.connected_channels),
            "plugins": self.engine.state_bus.plugin_names,
            "affordances": self.engine.cerebellar_relay.plugin_names,
            "turn_count": self.engine.turn_count,
            "clock": {
                "lived_hours": round(self.engine.clock.lived_hours, 2),
                "lived_ticks": self.engine.clock.lived_ticks,
                "wall_hours_elapsed": round(self.engine.clock.wall_hours_elapsed, 2),
                "event_seq": self.engine.clock.event_seq,
                "last_suspension_gap_hours": round(self.engine.clock.last_suspension_gap_hours, 2),
                "reconnect_suspension_gap_hours": round(self.reconnect_suspension_gap_hours, 2),
            },
            "metabolic": {
                "usage": metabolic_snap.get("usage_summary", {}),
                "limits": {
                    "llm_1h": limits.max_llm_calls_per_hour,
                    "llm_24h": limits.max_llm_calls_per_day,
                    "external_1h": limits.max_external_requests_per_hour,
                    "external_24h": limits.max_external_requests_per_day,
                    "contacts_24h": limits.max_contacts_per_day,
                },
            },
            "milieu": self.engine.milieu.snapshot(),
            "affect": {
                "valence": round(float(affect_snap.get("valence", 0.0)), 4),
                "arousal": round(float(affect_snap.get("arousal", 0.3)), 4),
                "reactance": round(float(affect_snap.get("reactance", 0.0)), 4),
            },
            "drives": {
                "unexpressed_material": round(float(vit_snap.get("unexpressed_material", 0.0)), 4),
                "shareable_salience": round(float(vit_snap.get("shareable_salience", 0.0)), 4),
                "explore_cool": round(float(vit_snap.get("explore_cool", 0.0)), 4),
                "create_cool": round(float(vit_snap.get("create_cool", 0.0)), 4),
            },
            "relation": current_relation,
            "interests": {
                "active_topics": self.engine.interest_graph.active_topics(),
                "nodes": interest_nodes,
            },
            "commitments": {
                "max_commitments": self.engine.commitment_queue.max_commitments,
                "active": active_commitments,
            },
            "immune": {
                "anti_repetition_turns_remaining": self.engine.immune.anti_repetition_turns_remaining,
                "lockin_lived_hours": round(self.engine.immune._lockin_lived_hours, 2),
                "l0_verified": self.engine.immune.verify_spine_integrity(self.engine.identity.l0_spine),
            },
            "habitat": {
                "enabled": self._notebook is not None,
                "note_count": len(habitat_notes),
                "recent_notes": habitat_notes[-5:],
            },
            "digital_context": self.engine.digital_context.model_dump() if self.engine.digital_context else None,
            "last_trace": last_trace_info,
            "last_pulse": last_pulse_info,
            "memories": {
                "core_count": len(core),
                "active_episodic_count": len(active_episodic),
                "archived_episodic_count": len(archived_episodic),
                "semantic_count": len(semantic),
                "recent_episodic": [
                    {
                        "id": m.id,
                        "content": m.content,
                        "emotional_sting": round(m.emotional_sting, 2),
                        "reconsolidation_count": m.reconsolidation_count,
                        "entity_id": m.entity_id,
                    }
                    for m in active_episodic[-5:]
                ],
                "recent_archived": [
                    {
                        "id": m.id,
                        "content": m.content,
                        "archived_at_hour": round(m.archived_at_hour or 0.0, 2),
                    }
                    for m in archived_episodic[-3:]
                ],
                "recent_semantic": [
                    {
                        "id": m.id,
                        "content": m.content,
                        "supersedes_id": m.supersedes_id,
                    }
                    for m in semantic[-5:]
                ],
            },
            "recent_audits": recent_audits,
        }

    def close(self) -> None:
        with self._lock:
            if self.engine.auto_persist:
                self.engine.save()
            if self._store is not None:
                self._store.close()
                self._store = None
