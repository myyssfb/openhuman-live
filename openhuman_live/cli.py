"""CLI entrypoint for openhuman-live."""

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
        description="Full-duplex real-time talking host powered by openHuman",
    )
    parser.add_argument("--host", default=None, help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default: 8765)")
    parser.add_argument("--instance", default=None, help="Default openHuman persona instance")
    parser.add_argument("--model", default=None, help="Realtime model ID (e.g. qwen3.8-omni-flash-realtime)")
    parser.add_argument("--voice", default=None, help="Voice ID (e.g. Tina, Cherry, Ethan)")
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
    if args.model:
        updates["model"] = args.model
    if args.voice:
        updates["voice"] = args.voice
    if args.db:
        updates["db_path"] = args.db
    if updates:
        settings = settings.model_copy(update=updates)

    url = f"http://{settings.host}:{settings.port}"
    print(f"openhuman-live starting at {url}")
    print(f"  instance : {settings.instance} (db={settings.db_path})")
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
