"""CLI entrypoint for openhuman-live (V0.4)."""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn

from openhuman_live.config import LiveSettings
from openhuman_live.server import create_app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="openhuman-live",
        description="Full-duplex real-time talking host powered by openHuman Core V0.4",
    )
    parser.add_argument("--host", default=None, help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default: 8765)")
    parser.add_argument(
        "--instance",
        default=None,
        help="Default openHuman V0.4 digital embryo (embryo_calm, embryo_sharp, autonomous_agent)",
    )
    parser.add_argument(
        "--entity",
        default=None,
        help="Initial cross-world contact entity_id (default: contact_earth)",
    )
    parser.add_argument(
        "--habitat-dir",
        default=None,
        help="Optional local jailed directory for SandboxNotebookAffordance private notes",
    )
    parser.add_argument("--model", default=None, help="Realtime model ID (e.g. qwen3.8-omni-flash-realtime)")
    parser.add_argument("--voice", default=None, help="Voice ID (e.g. Tina, Ethan, Cherry)")
    parser.add_argument("--db", default=None, help="SQLite persistence path (default: data/openhuman_live.db)")
    parser.add_argument("--open", action="store_true", dest="open_browser", help="Open browser automatically")
    args = parser.parse_args(argv)

    settings = LiveSettings.from_env()
    updates = {}
    if args.host:
        updates["host"] = args.host
    if args.port:
        updates["port"] = args.port
    if args.instance:
        updates["instance"] = args.instance
    if args.entity:
        updates["entity_id"] = args.entity
    if args.habitat_dir is not None:
        updates["habitat_root"] = args.habitat_dir
    if args.model:
        updates["model"] = args.model
    if args.voice:
        updates["voice"] = args.voice
    if args.db:
        updates["db_path"] = args.db
    if updates:
        settings = settings.model_copy(update=updates)

    url = f"http://{settings.host}:{settings.port}"
    print(f"openhuman-live v0.4.0 starting at {url}")
    print(f"  embryo   : {settings.instance} | entity_id={settings.entity_id}")
    print(f"  storage  : db={settings.db_path} | habitat={settings.habitat_root or 'disabled'}")
    print(f"  realtime : {settings.model} | voice={settings.voice} | vad={settings.vad_type}")
    if not settings.dashscope_api_key:
        print("  WARNING  : DASHSCOPE_API_KEY is not set! Copy .env.example to .env and fill your key.")

    if args.open_browser:
        def _open() -> None:
            time.sleep(1.0)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    app = create_app(settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
