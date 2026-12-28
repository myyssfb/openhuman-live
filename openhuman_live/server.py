"""FastAPI server for openhuman-live: serves the browser talking UI and proxies full-duplex audio."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from openhuman_live.config import LiveSettings
from openhuman_live.mind import AVAILABLE_INSTANCES, LiveMindSession
from openhuman_live.realtime_bridge import RealtimeVoiceBridge

STATIC_DIR = Path(__file__).parent / "static"

RECOMMENDED_MODELS = [
    "qwen3.8-omni-flash-realtime",
    "qwen3.5-omni-plus-realtime",
    "qwen3.5-omni-flash-realtime",
    "qwen3-omni-flash-realtime",
]

RECOMMENDED_VOICES = [
    {"id": "Tina", "label": "Tina（自然女声 · 默认）"},
    {"id": "Cherry", "label": "Cherry（温和女声）"},
    {"id": "Ethan", "label": "Ethan（沉稳男声）"},
    {"id": "Chelsie", "label": "Chelsie（轻快女声）"},
]


def create_app(settings: LiveSettings | None = None) -> FastAPI:
    cfg = settings or LiveSettings.from_env()
    app = FastAPI(title="openhuman-live", version="0.1.0")
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/meta")
    async def meta() -> dict[str, Any]:
        return {
            "has_api_key": bool(cfg.dashscope_api_key),
            "default_instance": cfg.instance,
            "default_model": cfg.model,
            "default_voice": cfg.voice,
            "default_vad": cfg.vad_type,
            "instances": AVAILABLE_INSTANCES,
            "models": RECOMMENDED_MODELS,
            "voices": RECOMMENDED_VOICES,
            "db_path": cfg.db_path,
        }

    @app.websocket("/ws/live")
    async def ws_live(
        websocket: WebSocket,
        instance: str = Query(default=""),
        model: str = Query(default=""),
        voice: str = Query(default=""),
        vad: str = Query(default=""),
    ) -> None:
        await websocket.accept()
        selected_instance = instance.strip() or cfg.instance
        selected_model = model.strip() or cfg.model
        selected_voice = voice.strip() or cfg.voice
        selected_vad = vad.strip() or cfg.vad_type

        mind = LiveMindSession(cfg, instance_name=selected_instance)
        bridge = RealtimeVoiceBridge(
            browser_ws=websocket,
            settings=cfg,
            mind=mind,
            model=selected_model,
            voice=selected_voice,
            vad_type=selected_vad,
        )
        try:
            await bridge.run()
        finally:
            mind.close()

    return app
