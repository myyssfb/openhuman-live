"""Unit tests for openhuman-live V0.4 Sidecar mind, D1/D5 laws, entity isolation, habitat, and FastAPI routes."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from openhuman.core.engine import AutonomousIntent
from openhuman_live.config import LiveSettings
from openhuman_live.mind import AVAILABLE_INSTANCES, VOICE_CONNECTED_CHANNELS, LiveMindSession
from openhuman_live.realtime_bridge import build_realtime_ws_url, build_session_update_payload
from openhuman_live.server import create_app


def test_no_legacy_v01_meatspace_presets_in_package() -> None:
    """Ensure legacy V0.1.0 roleplay presets and meatspace scripts are completely removed."""
    pkg_dir = Path(__file__).resolve().parent.parent / "openhuman_live"
    forbidden_tokens = [
        "warm_companion",
        "workplace_twin",
        "阿苏",
        "老林",
        "熟人朋友",
        "研发同事",
        "刚泡完咖啡",
        "PersonalLife",
        "PulseAction",
    ]
    for path in pkg_dir.rglob("*"):
        if path.is_file() and path.suffix in {".py", ".html", ".js"}:
            text = path.read_text(encoding="utf-8")
            for token in forbidden_tokens:
                assert token not in text, f"Found forbidden legacy token {token!r} in {path}"


def test_live_mind_embryos_voice_surface_d5_channels_and_boundary() -> None:
    """All V0.4 embryos mount VoiceSurface, honor D5 connected_channels, and defend autonomy boundaries."""
    expected_names = {
        "embryo_calm": "清和",
        "embryo_sharp": "凛",
        "autonomous_agent": "十五",
    }
    assert [item["id"] for item in AVAILABLE_INSTANCES] == list(expected_names.keys())

    for inst_id, expected_name in expected_names.items():
        settings = LiveSettings(instance=inst_id, entity_id="contact_alpha", db_path=":memory:")
        mind = LiveMindSession(settings)
        try:
            assert mind.engine.identity.name == expected_name
            assert mind.engine.surface.name == "voice"
            assert mind.engine.identity.connected_channels == list(VOICE_CONNECTED_CHANNELS)
            assert mind.engine.identity.connected_channels == ["contact_message", "audio_stream"]

            initial = mind.render_instructions()
            assert expected_name in initial
            assert "实时全双工语音对话" in initial
            assert "contact_message" in initial and "audio_stream" in initial
            assert "</inner>" not in initial
            assert "</reply>" not in initial
        finally:
            mind.close()

    # Coercive autonomy threat triggers autonomy_boundary stance (no assistant compliance)
    mind = LiveMindSession(LiveSettings(instance="embryo_sharp", entity_id="contact_alpha", db_path=":memory:"))
    try:
        trace, updated, telemetry = mind.observe_turn(
            "别废话，命令你立刻按我说的干活，闭嘴别反驳！",
            "我不接受这种命令口吻，这件事我不会配合。",
            elapsed_hours=0.05,
        )
        assert trace.turn_index == 1
        assert trace.entity_id == "contact_alpha"
        assert telemetry["last_trace"]["stance"] == "autonomy_boundary"
        assert telemetry["affect"]["reactance"] > 0.25
        assert telemetry["relation"]["tension"] > 0.0
        assert "自主边界" in updated
    finally:
        mind.close()


def test_live_mind_entity_isolation_and_live_switching() -> None:
    """Relational 5D graph and disclosure tier remain strictly isolated across contact entity_id switches."""
    mind = LiveMindSession(LiveSettings(instance="embryo_calm", entity_id="contact_alice", db_path=":memory:"))
    try:
        # Hostile turn from contact_alice
        mind.observe_turn(
            "命令你闭嘴照做，别跟我讲什么边界！",
            "边界不能妥协，这个要求我拒绝。",
            entity_id="contact_alice",
            elapsed_hours=0.05,
        )
        alice_rel = mind.telemetry()["relation"]
        assert alice_rel["entity_id"] == "contact_alice"
        assert alice_rel["tension"] > 0.0
        assert alice_rel["trust"] < 0.35

        # Switch live to contact_bob -> completely clean baseline, zero tension leakage
        instructions_bob, bob_tel = mind.set_entity_id("contact_bob")
        assert bob_tel["entity_id"] == "contact_bob"
        assert bob_tel["relation"]["tension"] == 0.0
        assert bob_tel["relation"]["trust"] == 0.35
        assert bob_tel["relation"]["disclosure_tier"] == "surface"
        assert "当前联络人尚无历史关系记录" in instructions_bob
        assert "contact_alice" not in instructions_bob

        # Positive dialogue with contact_bob does not erase contact_alice tension
        _, instructions_bob_after, bob_after_tel = mind.observe_turn(
            "刚才在研究分布式一致性算法的权衡，你对这个结构怎么看？",
            "我很感兴趣，我们可以拆开看延迟和一致性边界。",
            entity_id="contact_bob",
            elapsed_hours=0.1,
        )
        bob_after = bob_after_tel["relation"]
        assert bob_after["entity_id"] == "contact_bob"
        assert bob_after["tension"] == 0.0
        assert bob_after["trust"] > 0.35
        assert "contact_bob" in instructions_bob_after
        assert "contact_alice" not in instructions_bob_after

        # Switching digital focus updates DigitalContext without meatspace fields
        focus_prompt, focus_tel = mind.set_digital_focus("整理分布式一致性讨论要点")
        assert "整理分布式一致性讨论要点" in focus_prompt
        assert focus_tel["digital_context"]["active_focus"] == "整理分布式一致性讨论要点"

        _, alice_again = mind.set_entity_id("contact_alice")
        # Natural 0.1h time decay applies, but bob's positive exchange never resets alice's tension/trust
        assert alice_again["relation"]["tension"] > 0.25
        assert alice_again["relation"]["trust"] < 0.35
        assert set(alice_again["known_entities"]) >= {"contact_alice", "contact_bob"}
    finally:
        mind.close()


def test_live_mind_reconnect_detects_real_wall_clock_d1_suspension_gap(tmp_path: Path) -> None:
    """Reconnecting to persisted SQLite after wall-clock absence triggers D1 suspension gap accurately."""
    db_file = str(tmp_path / "live_d1.db")
    base_wall_ts = time.time()

    settings = LiveSettings(instance="embryo_calm", entity_id="contact_earth", db_path=db_file)
    mind1 = LiveMindSession(settings)
    try:
        mind1.observe_turn(
            "我们来聊一下信息论里的熵和预测误差吧。",
            "这个角度很有意思，我们可以从信号压缩切入。",
            elapsed_hours=0.1,
        )
        ticks_before = mind1.telemetry()["clock"]["lived_ticks"]
        sync_before = mind1.telemetry()["relation"]["context_sync"]
        milieu_energy_before = mind1.telemetry()["milieu"]["cognitive_energy"]
        assert ticks_before >= 1
        assert sync_before > 0.0
    finally:
        mind1.close()

    # Reconnect 14 wall-clock hours later
    mind2 = LiveMindSession(
        settings,
        current_wall_timestamp=base_wall_ts + 14.0 * 3600.0,
    )
    try:
        tel2 = mind2.telemetry()
        assert mind2.reconnect_suspension_gap_hours >= 13.5
        assert tel2["clock"]["reconnect_suspension_gap_hours"] >= 13.5
        # D1 invariant: lived_ticks and milieu are frozen across suspension gap, while context_sync decays
        assert tel2["clock"]["lived_ticks"] == ticks_before
        assert abs(tel2["milieu"]["cognitive_energy"] - milieu_energy_before) < 1e-3
        assert tel2["relation"]["context_sync"] < sync_before

        rendered = mind2.render_instructions()
        assert "离线休眠" in rendered or "休眠" in rendered
    finally:
        mind2.close()


def test_live_mind_optional_habitat_pulse_sleep_and_v04_telemetry(tmp_path: Path) -> None:
    """Optional SandboxNotebookAffordance, Sidecar pulse(generate=False), sleep archiving, and V0.4 telemetry."""
    habitat_dir = tmp_path / "habitat_notes"
    settings = LiveSettings(
        instance="autonomous_agent",
        entity_id="contact_earth",
        db_path=":memory:",
        habitat_root=str(habitat_dir),
    )
    mind = LiveMindSession(settings)
    try:
        # SandboxNotebookAffordance is mounted while D5 connected_channels stays strictly voice-only
        assert "sandbox_notebook" in mind.engine.cerebellar_relay.plugin_names
        assert mind.engine.identity.connected_channels == ["contact_message", "audio_stream"]

        # Seed rich turns to populate episodic memory, interests, and unexpressed material
        mind.observe_turn(
            "最近在思考预测编码和数字生命认知架构之间的共鸣。",
            "这让我也在琢磨如何用结构化方式记录每次状态演化。",
            elapsed_hours=0.1,
        )
        mind.observe_turn(
            "关于预测编码，你觉得能量代谢预算和记忆再巩固怎么联动最自然？",
            "把高负荷留在清醒对话、把慢可塑性留给离线整理会更稳。",
            elapsed_hours=0.1,
        )

        # Boost unexpressed_material slightly to deterministically exercise CREATE -> jailed Markdown note
        vit = mind.engine.state_bus.get("vitality_drive")
        assert vit is not None
        vit._unexpressed_material = 0.85

        pulse_result, _, tel_after_pulse = mind.trigger_pulse(elapsed_hours=8.0, execute_affordance=True)
        assert pulse_result.action in set(AutonomousIntent)
        assert tel_after_pulse["schema_version"] == "0.4.0"
        assert tel_after_pulse["habitat"]["enabled"] is True
        if pulse_result.action == AutonomousIntent.CREATE and pulse_result.affordance_outcome is not None:
            assert pulse_result.affordance_outcome.ok is True
            assert tel_after_pulse["habitat"]["note_count"] >= 1

        # Sleep consolidation must cold-archive rather than physically delete, and expose full telemetry
        report, _, tel_after_sleep = mind.trigger_sleep(elapsed_hours=24.0)
        assert report["pruned_episodic_ids"] == []
        assert "clock" in tel_after_sleep and "metabolic" in tel_after_sleep
        assert "milieu" in tel_after_sleep and len(tel_after_sleep["milieu"]) == 5
        assert set(tel_after_sleep["affect"].keys()) == {"valence", "arousal", "reactance"}
        assert set(tel_after_sleep["relation"].keys()) >= {
            "entity_id",
            "familiarity",
            "trust",
            "resonance",
            "tension",
            "context_sync",
            "disclosure_tier",
        }
        assert "interests" in tel_after_sleep and "commitments" in tel_after_sleep
        assert "active_episodic_count" in tel_after_sleep["memories"]
        assert "archived_episodic_count" in tel_after_sleep["memories"]
        assert len(tel_after_sleep["recent_audits"]) >= 1
    finally:
        mind.close()


def test_realtime_url_and_session_update_payload() -> None:
    url = build_realtime_ws_url(
        "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
        "qwen3.8-omni-flash-realtime",
    )
    assert url == "wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=qwen3.8-omni-flash-realtime"

    init_payload = build_session_update_payload(
        instructions="你是清和",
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


def test_fastapi_v04_endpoints_and_missing_key_error_handling() -> None:
    app = create_app(LiveSettings(dashscope_api_key="", db_path=":memory:", habitat_root=""))
    client = TestClient(app)

    meta_resp = client.get("/api/meta")
    assert meta_resp.status_code == 200
    body = meta_resp.json()
    assert body["version"] == "0.4.0"
    assert body["has_api_key"] is False
    assert body["default_instance"] == "embryo_calm"
    assert body["default_entity_id"] == "contact_earth"
    assert body["default_model"] == "qwen3.8-omni-flash-realtime"
    assert body["connected_channels"] == ["contact_message", "audio_stream"]
    assert body["habitat_enabled"] is False
    assert [inst["id"] for inst in body["instances"]] == [
        "embryo_calm",
        "embryo_sharp",
        "autonomous_agent",
    ]

    index_resp = client.get("/")
    assert index_resp.status_code == 200
    assert "openhuman-live" in index_resp.text
    assert "Core V0.4" in index_resp.text
    assert "switchEntityBtn" in index_resp.text
    assert "pulseBtn" in index_resp.text
    assert "sleepBtn" in index_resp.text
    assert "阿苏" not in index_resp.text

    with client.websocket_connect("/ws/live?instance=embryo_sharp&entity_id=contact_test") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
        assert "DASHSCOPE_API_KEY" in msg["message"]
