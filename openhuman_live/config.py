"""Zero-dependency environment + .env configuration for openhuman-live (Core V0.4)."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel


def load_dotenv(path: str | Path = ".env") -> dict[str, str]:
    file_path = Path(path)
    loaded: dict[str, str] = {}
    if not file_path.exists():
        return loaded
    for raw_line in file_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        loaded[key] = val
    return loaded


class LiveSettings(BaseModel):
    """Runtime settings for the real-time voice bridge & openHuman V0.4 sidecar."""

    dashscope_api_key: str = ""
    realtime_url: str = "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
    model: str = "qwen3.8-omni-flash-realtime"
    voice: str = "Tina"
    vad_type: str = "server_vad"

    instance: str = "embryo_calm"
    entity_id: str = "contact_earth"
    db_path: str = "data/openhuman_live.db"
    habitat_root: str = ""

    # Optional openHuman V0.4 sidecar LLM 4D appraiser / consolidation / embedder settings
    openhuman_base_url: str = ""
    openhuman_api_key: str = ""
    openhuman_model: str = ""
    openhuman_appraiser_model: str = ""
    openhuman_embed_base_url: str = ""
    openhuman_embed_api_key: str = ""
    openhuman_embed_model: str = ""

    host: str = "127.0.0.1"
    port: int = 8765

    @classmethod
    def from_env(cls, env_file: str | Path = ".env") -> LiveSettings:
        file_vars = load_dotenv(env_file)

        def get(key: str, default: str = "") -> str:
            val = os.environ.get(key)
            if val is not None and val != "":
                return val
            return file_vars.get(key, default)

        model = get("OPENHUMAN_MODEL", "")
        return cls(
            dashscope_api_key=get("DASHSCOPE_API_KEY", get("LIVE_API_KEY", "")),
            realtime_url=get("LIVE_REALTIME_URL", "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"),
            model=get("LIVE_MODEL", "qwen3.8-omni-flash-realtime"),
            voice=get("LIVE_VOICE", "Tina"),
            vad_type=get("LIVE_VAD_TYPE", "server_vad"),
            instance=get("LIVE_INSTANCE", "embryo_calm"),
            entity_id=get("LIVE_ENTITY_ID", "contact_earth"),
            db_path=get("LIVE_DB_PATH", "data/openhuman_live.db"),
            habitat_root=get("LIVE_HABITAT_ROOT", ""),
            openhuman_base_url=get("OPENHUMAN_BASE_URL", ""),
            openhuman_api_key=get("OPENHUMAN_API_KEY", ""),
            openhuman_model=model,
            openhuman_appraiser_model=get("OPENHUMAN_APPRAISER_MODEL", model),
            openhuman_embed_base_url=get("OPENHUMAN_EMBED_BASE_URL", ""),
            openhuman_embed_api_key=get("OPENHUMAN_EMBED_API_KEY", ""),
            openhuman_embed_model=get("OPENHUMAN_EMBED_MODEL", ""),
            host=get("LIVE_HOST", "127.0.0.1"),
            port=int(get("LIVE_PORT", "8765")),
        )
