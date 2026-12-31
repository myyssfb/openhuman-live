"""DashScope / Qwen-Omni-Realtime full-duplex WebSocket bridge + openHuman V0.4 Sidecar coordinator."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any
from urllib.parse import urlencode

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from openhuman.core.engine import AutonomousIntent
from openhuman_live.config import LiveSettings
from openhuman_live.mind import LiveMindSession

logger = logging.getLogger("openhuman_live.bridge")


def build_realtime_ws_url(base_url: str, model: str) -> str:
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}{urlencode({'model': model})}"


def build_session_update_payload(
    *,
    instructions: str,
    voice: str,
    vad_type: str = "server_vad",
    include_audio_config: bool = True,
) -> dict[str, Any]:
    """Build DashScope Qwen-Omni-Realtime compliant session.update event."""
    session: dict[str, Any] = {
        "instructions": instructions,
    }
    if include_audio_config:
        session["modalities"] = ["text", "audio"]
        session["voice"] = voice
        session["input_audio_format"] = "pcm"
        session["output_audio_format"] = "pcm"
        if vad_type == "semantic_vad":
            session["turn_detection"] = {"type": "semantic_vad"}
        else:
            session["turn_detection"] = {
                "type": "server_vad",
                "threshold": 0.5,
                "silence_duration_ms": 700,
            }
    return {
        "type": "session.update",
        "session": session,
    }


class RealtimeVoiceBridge:
    """Bridges one browser live session to Qwen-Omni-Realtime with openHuman V0.4 Sidecar."""

    def __init__(
        self,
        *,
        browser_ws: WebSocket,
        settings: LiveSettings,
        mind: LiveMindSession,
        model: str,
        voice: str,
        vad_type: str,
    ) -> None:
        self.browser_ws = browser_ws
        self.settings = settings
        self.mind = mind
        self.model = model
        self.voice = voice
        self.vad_type = vad_type

        self._upstream_ws: Any = None
        self._upstream_send_lock = asyncio.Lock()
        self._browser_send_lock = asyncio.Lock()

        # Transcript pairing state (ASR user transcript and assistant audio transcript can finish in either order)
        self._pending_user_text: str = ""
        self._pending_assistant_chunks: list[str] = []
        self._pending_assistant_final: str = ""
        self._awaiting_user_after_response: bool = False
        self._turn_commit_task: asyncio.Task[None] | None = None
        self._closed = False

    async def _send_browser_json(self, payload: dict[str, Any]) -> None:
        if self._closed:
            return
        async with self._browser_send_lock:
            try:
                await self.browser_ws.send_text(json.dumps(payload, ensure_ascii=False))
            except Exception:
                self._closed = True

    async def _send_browser_pcm(self, pcm_bytes: bytes) -> None:
        if self._closed or not pcm_bytes:
            return
        async with self._browser_send_lock:
            try:
                await self.browser_ws.send_bytes(pcm_bytes)
            except Exception:
                self._closed = True

    async def _send_upstream_json(self, payload: dict[str, Any]) -> None:
        if self._upstream_ws is None or self._closed:
            return
        async with self._upstream_send_lock:
            await self._upstream_ws.send(json.dumps(payload, ensure_ascii=False))

    async def run(self) -> None:
        if not self.settings.dashscope_api_key:
            await self._send_browser_json(
                {
                    "type": "error",
                    "message": "缺少 DASHSCOPE_API_KEY。请在 openhuman-live/.env 中配置百炼 API Key 后重连。",
                }
            )
            return

        url = build_realtime_ws_url(self.settings.realtime_url, self.model)
        await self._send_browser_json(
            {
                "type": "status",
                "state": "connecting",
                "detail": f"正在连接 {self.model} ({self.voice}) · 联络人[{self.mind.entity_id}]...",
            }
        )
        initial_telemetry = self.mind.telemetry()
        await self._send_browser_json({"type": "mind_state", "data": initial_telemetry})
        if self.mind.reconnect_suspension_gap_hours > 0.0:
            await self._send_browser_json(
                {
                    "type": "suspension_event",
                    "gap_hours": self.mind.reconnect_suspension_gap_hours,
                }
            )

        try:
            async with websockets.connect(
                url,
                additional_headers={"Authorization": f"Bearer {self.settings.dashscope_api_key}"},
                open_timeout=12,
                max_size=16 * 1024 * 1024,
            ) as upstream_ws:
                self._upstream_ws = upstream_ws

                # Wait for initial session.created so we immediately configure instructions + audio format
                first_raw = await asyncio.wait_for(upstream_ws.recv(), timeout=12)
                first_event = json.loads(first_raw)
                logger.info("Upstream initial event: %s", first_event.get("type"))
                if first_event.get("type") == "error":
                    await self._send_browser_json(
                        {
                            "type": "error",
                            "message": str(first_event.get("error", first_event)),
                        }
                    )
                    return

                instructions = await asyncio.to_thread(self.mind.render_instructions)
                await self._send_upstream_json(
                    build_session_update_payload(
                        instructions=instructions,
                        voice=self.voice,
                        vad_type=self.vad_type,
                        include_audio_config=True,
                    )
                )
                await self._send_browser_json(
                    {
                        "type": "status",
                        "state": "ready",
                        "detail": f"已连接 {self.model} · 联络人[{self.mind.entity_id}] · 随时开口或打断",
                    }
                )

                up_task = asyncio.create_task(self._upstream_to_browser_loop())
                down_task = asyncio.create_task(self._browser_to_upstream_loop())
                done, pending = await asyncio.wait(
                    {up_task, down_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                for task in done:
                    exc = task.exception()
                    if exc and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                        logger.warning("Bridge loop exited with error: %s", exc)
        except Exception as exc:
            logger.exception("Realtime bridge error")
            await self._send_browser_json(
                {
                    "type": "error",
                    "message": f"实时语音通道连接失败：{type(exc).__name__}: {exc}",
                }
            )
        finally:
            self._closed = True
            if self._turn_commit_task and not self._turn_commit_task.done():
                self._turn_commit_task.cancel()

    async def _browser_to_upstream_loop(self) -> None:
        while not self._closed:
            msg = await self.browser_ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break

            raw_bytes = msg.get("bytes")
            if raw_bytes:
                b64_audio = base64.b64encode(raw_bytes).decode("ascii")
                await self._send_upstream_json(
                    {
                        "type": "input_audio_buffer.append",
                        "audio": b64_audio,
                    }
                )
                continue

            raw_text = msg.get("text")
            if not raw_text:
                continue

            try:
                cmd = json.loads(raw_text)
            except json.JSONDecodeError:
                continue

            cmd_type = cmd.get("type", "")
            if cmd_type == "text_input":
                text = str(cmd.get("text", "")).strip()
                if text:
                    self._pending_user_text = text
                    await self._send_browser_json({"type": "transcript", "role": "user", "text": text, "final": True})
                    await self._send_upstream_json(
                        {
                            "type": "conversation.item.create",
                            "item": {
                                "type": "message",
                                "role": "user",
                                "content": [{"type": "input_text", "text": text}],
                            },
                        }
                    )
                    await self._send_upstream_json({"type": "response.create"})
            elif cmd_type == "interrupt":
                await self._send_upstream_json({"type": "response.cancel"})
                await self._send_browser_json({"type": "barge_in"})
            elif cmd_type == "switch_entity":
                new_eid = str(cmd.get("entity_id", "")).strip()
                if new_eid:
                    instructions, telemetry = await asyncio.to_thread(self.mind.set_entity_id, new_eid)
                    await self._send_upstream_json(
                        build_session_update_payload(
                            instructions=instructions,
                            voice=self.voice,
                            vad_type=self.vad_type,
                            include_audio_config=False,
                        )
                    )
                    await self._send_browser_json({"type": "mind_state", "data": telemetry})
                    await self._send_browser_json({"type": "entity_switched", "entity_id": self.mind.entity_id})
            elif cmd_type == "pulse":
                elapsed = float(cmd.get("elapsed_hours", 8.0))
                await self._handle_pulse(elapsed)
            elif cmd_type == "sleep":
                elapsed = float(cmd.get("elapsed_hours", 24.0))
                await self._handle_sleep(elapsed)
            elif cmd_type in ("digital_context", "ambient"):
                focus = str(cmd.get("active_focus") or cmd.get("current_activity") or "").strip()
                if focus:
                    instructions, telemetry = await asyncio.to_thread(self.mind.set_digital_focus, focus)
                    await self._send_upstream_json(
                        build_session_update_payload(
                            instructions=instructions,
                            voice=self.voice,
                            vad_type=self.vad_type,
                            include_audio_config=False,
                        )
                    )
                    await self._send_browser_json({"type": "mind_state", "data": telemetry})
            elif cmd_type == "ping":
                await self._send_browser_json({"type": "pong"})

    async def _upstream_to_browser_loop(self) -> None:
        assert self._upstream_ws is not None
        async for raw in self._upstream_ws:
            if isinstance(raw, bytes):
                await self._send_browser_pcm(raw)
                continue

            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue

            etype = str(event.get("type", ""))

            # 1. Audio stream down to browser speaker (PCM16 24kHz)
            if etype in ("response.audio.delta", "response.output_audio.delta"):
                delta_b64 = event.get("delta") or ""
                if delta_b64:
                    await self._send_browser_pcm(base64.b64decode(delta_b64))
                continue

            # 2. Instant barge-in when user starts speaking
            if etype == "input_audio_buffer.speech_started":
                await self._send_browser_json({"type": "barge_in"})
                await self._send_browser_json({"type": "status", "state": "listening", "detail": "正在听你说..."})
                continue

            if etype == "input_audio_buffer.speech_stopped":
                await self._send_browser_json({"type": "status", "state": "thinking", "detail": "在组织回复..."})
                continue

            # 3. User speech transcription finalized
            if etype == "conversation.item.input_audio_transcription.completed":
                user_text = str(event.get("transcript", "")).strip()
                if user_text:
                    self._pending_user_text = user_text
                    await self._send_browser_json(
                        {"type": "transcript", "role": "user", "text": user_text, "final": True}
                    )
                    if self._awaiting_user_after_response and self._pending_assistant_final:
                        self._awaiting_user_after_response = False
                        await self._commit_observed_turn()
                continue

            # 4. Assistant transcript streaming & completion
            if etype in ("response.audio_transcript.delta", "response.output_audio_transcript.delta", "response.text.delta"):
                delta_txt = str(event.get("delta", ""))
                if delta_txt:
                    self._pending_assistant_chunks.append(delta_txt)
                    await self._send_browser_json(
                        {
                            "type": "transcript",
                            "role": "assistant",
                            "text": "".join(self._pending_assistant_chunks),
                            "final": False,
                        }
                    )
                continue

            if etype in ("response.audio_transcript.done", "response.output_audio_transcript.done", "response.text.done"):
                final_txt = str(event.get("transcript") or event.get("text") or "").strip()
                if not final_txt and self._pending_assistant_chunks:
                    final_txt = "".join(self._pending_assistant_chunks).strip()
                if final_txt:
                    self._pending_assistant_final = final_txt
                    await self._send_browser_json(
                        {"type": "transcript", "role": "assistant", "text": final_txt, "final": True}
                    )
                continue

            if etype == "response.created":
                self._pending_assistant_chunks = []
                self._pending_assistant_final = ""
                await self._send_browser_json({"type": "status", "state": "speaking", "detail": "正在说话..."})
                continue

            if etype == "response.done":
                if not self._pending_assistant_final and self._pending_assistant_chunks:
                    self._pending_assistant_final = "".join(self._pending_assistant_chunks).strip()
                await self._send_browser_json(
                    {"type": "status", "state": "ready", "detail": f"联络人[{self.mind.entity_id}] · 随时可以说话"}
                )
                if self._pending_user_text or self._pending_assistant_final:
                    if self._pending_user_text:
                        await self._commit_observed_turn()
                    else:
                        # Wait briefly in case ASR transcription finishes slightly after response.done
                        self._awaiting_user_after_response = True
                        self._schedule_delayed_commit()
                continue

            if etype == "session.updated":
                await self._send_browser_json({"type": "session_synced", "ok": True})
                continue

            if etype == "error":
                err = event.get("error", event)
                await self._send_browser_json({"type": "error", "message": f"上游报错: {err}"})

    def _schedule_delayed_commit(self) -> None:
        if self._turn_commit_task and not self._turn_commit_task.done():
            self._turn_commit_task.cancel()

        async def _delayed() -> None:
            await asyncio.sleep(1.2)
            if self._awaiting_user_after_response and self._pending_assistant_final:
                self._awaiting_user_after_response = False
                await self._commit_observed_turn()

        self._turn_commit_task = asyncio.create_task(_delayed())

    async def _commit_observed_turn(self) -> None:
        user_text = self._pending_user_text.strip()
        assistant_text = self._pending_assistant_final.strip()
        self._pending_user_text = ""
        self._pending_assistant_chunks = []
        self._pending_assistant_final = ""

        if not user_text and not assistant_text:
            return

        # Run openHuman V0.4 sidecar cognition off the audio event loop
        _, instructions, telemetry = await asyncio.to_thread(
            self.mind.observe_turn,
            user_text or "（语音互动）",
            assistant_text,
        )
        await self._send_browser_json({"type": "mind_state", "data": telemetry})

        # Push refreshed L0/milieu/entity-specific relational context & memories into the live Realtime session
        try:
            await self._send_upstream_json(
                build_session_update_payload(
                    instructions=instructions,
                    voice=self.voice,
                    vad_type=self.vad_type,
                    include_audio_config=False,
                )
            )
        except Exception as exc:
            logger.warning("Failed to push session.update instructions: %s", exc)

    async def _handle_pulse(self, elapsed_hours: float) -> None:
        result, instructions, telemetry = await asyncio.to_thread(self.mind.trigger_pulse, elapsed_hours)
        await self._send_browser_json(
            {
                "type": "pulse_event",
                "action": result.action.value,
                "reason": result.reason,
                "drive": result.drive.drive_type if result.drive else None,
                "urgency": round(result.drive.urgency, 2) if result.drive else None,
                "target_entity_id": result.target_entity_id,
                "ambivalence": result.ambivalence.summary if result.ambivalence else None,
                "affordance_summary": result.affordance_outcome.summary if result.affordance_outcome else None,
                "metabolic_capped": result.metabolic_capped,
            }
        )
        await self._send_browser_json({"type": "mind_state", "data": telemetry})

        # Refresh session instructions first
        await self._send_upstream_json(
            build_session_update_payload(
                instructions=instructions,
                voice=self.voice,
                vad_type=self.vad_type,
                include_audio_config=False,
            )
        )

        # Only when genuine CONTACT drive fires for the active contact (unblocked by tension/unanswered gates)
        # do we ask the live voice model to speak up naturally; non-social CREATE/EXPLORE stays silent & self-contained!
        if (
            result.action == AutonomousIntent.CONTACT
            and result.prompt
            and (result.target_entity_id is None or result.target_entity_id == self.mind.entity_id)
        ):
            await self._send_upstream_json(
                {
                    "type": "conversation.item.create",
                    "item": {
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "input_text", "text": result.prompt}],
                    },
                }
            )
            await self._send_upstream_json({"type": "response.create"})

    async def _handle_sleep(self, elapsed_hours: float) -> None:
        report, instructions, telemetry = await asyncio.to_thread(self.mind.trigger_sleep, elapsed_hours)
        await self._send_browser_json({"type": "sleep_event", "report": report})
        await self._send_browser_json({"type": "mind_state", "data": telemetry})
        await self._send_upstream_json(
            build_session_update_payload(
                instructions=instructions,
                voice=self.voice,
                vad_type=self.vad_type,
                include_audio_config=False,
            )
        )
