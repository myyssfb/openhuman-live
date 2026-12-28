"""Unit tests for openhuman-live Sidecar mind, Realtime protocol payloads, and FastAPI routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from openhuman.core.engine import PulseAction
from openhuman_live.config import LiveSettings
from openhuman_live.mind import LiveMindSession
from openhuman_live.realtime_bridge import build_realtime_ws_url, build_session_update_payload
from openhuman_live.server import create_app


def test_live_mind_session_uses_voice_surface_and_updates_instructions() -> None:
    settings = LiveSettings(instance="warm_companion", db_path=":memory:")
    mind = LiveMindSession(settings)
    try:
        assert mind.engine.surface.name == "voice"
        initial = mind.render_instructions()
        assert "阿苏" in initial
        assert "实时全双工语音对话" in initial
        assert "</inner>" not in initial

        trace, updated, telemetry = mind.observe_turn(
            "你说的都是废话，一点用都没有，别敷衍我了。",
            "行，那我不说了。",
            elapsed_hours=0.05,
        )
        assert trace.turn_index == 1
        assert telemetry["turn_count"] == 1
        assert telemetry["last_trace"]["stance"] == "stop_here"
        assert "边界与收敛姿态" in updated
    finally:
        mind.close()


def test_live_mind_sidecar_pulse_initiates_without_external_llm() -> None:
    settings = LiveSettings(instance="autonomous_agent", db_path=":memory:")
    mind = LiveMindSession(settings)
    try:
        mind.observe_turn("最近在测实时语音交互。", "挺有意思，慢慢聊。", elapsed_hours=0.0)
        result, _, telemetry = mind.trigger_pulse(elapsed_hours=14.0)
        assert result.action == PulseAction.INITIATE
        assert result.prompt != ""
        assert telemetry["last_pulse"]["initiated"] is True
    finally:
        mind.close()


def test_realtime_url_and_session_update_payload() -> None:
    url = build_realtime_ws_url(
        "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
        "qwen3.8-omni-flash-realtime",
    )
    assert url == "wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=qwen3.8-omni-flash-realtime"

    init_payload = build_session_update_payload(
        instructions="你是阿苏",
        voice="Tina",
        vad_type="server_vad",
        include_audio_config=True,
    )
    assert init_payload["type"] == "session.update"
    assert init_payload["session"]["input_audio_format"] == "pcm"
    assert init_payload["session"]["output_audio_format"] == "pcm"
    assert init_payload["session"]["voice"] == "Tina"
    assert init_payload["session"]["turn_detection"]["type"] == "server_vad"

    refresh_payload = build_session_update_payload(
        instructions="更新后的状态",
        voice="Tina",
        include_audio_config=False,
    )
    assert refresh_payload["session"] == {"instructions": "更新后的状态"}


def test_fastapi_endpoints_and_missing_key_error_handling() -> None:
    app = create_app(LiveSettings(dashscope_api_key="", db_path=":memory:"))
    client = TestClient(app)

    meta_resp = client.get("/api/meta")
    assert meta_resp.status_code == 200
    body = meta_resp.json()
    assert body["has_api_key"] is False
    assert body["default_model"] == "qwen3.8-omni-flash-realtime"
    assert len(body["instances"]) >= 3

    index_resp = client.get("/")
    assert index_resp.status_code == 200
    assert "openhuman-live" in index_resp.text

    with client.websocket_connect("/ws/live?instance=warm_companion") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
        assert "DASHSCOPE_API_KEY" in msg["message"]
