"""Local HTTP bridge serving the futuristic Web HUD on 127.0.0.1:8765.

Binds strictly to localhost (127.0.0.1) and adds CORS + Private Network Access
headers so both http://127.0.0.1:8765 and https://aaaaasadi.github.io/jarvis-assistant/
can execute whitelisted Windows commands safely when the bridge is running.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import threading
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from core.config import PROJECT_ROOT
from core.dispatcher import CommandDispatcher


def _collect_telemetry() -> dict[str, str]:
    info = {
        "os": f"Windows {platform.release()}",
        "cpu": "N/A",
        "ram": "N/A",
        "battery": "N/A",
    }
    try:
        import psutil

        info["cpu"] = f"{psutil.cpu_percent(interval=0.08):.0f}%"
        info["ram"] = f"{psutil.virtual_memory().percent:.0f}%"
        bat = psutil.sensors_battery()
        if bat is not None:
            info["battery"] = f"{round(bat.percent)}% {'CHG' if bat.power_plugged else 'BAT'}"
    except ImportError:
        pass
    return info


class _HudHandler(SimpleHTTPRequestHandler):
    """Serves index.html + web/ assets and JSON bridge endpoints."""

    def __init__(
        self,
        *args: Any,
        dispatcher: CommandDispatcher,
        logger: logging.Logger,
        **kwargs: Any,
    ) -> None:
        self.dispatcher = dispatcher
        self.logger = logger
        super().__init__(*args, directory=str(PROJECT_ROOT), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        self.logger.debug("HUD HTTP: " + format, *args)

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        super().end_headers()

    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.end_headers()

    def do_GET(self) -> None:
        clean_path = self.path.split("?", 1)[0]
        if clean_path == "/api/status":
            self._send_json(
                {
                    "ok": True,
                    "mode": self.dispatcher.state.mode.value,
                    "telemetry": _collect_telemetry(),
                }
            )
            return

        # Restrict static file serving strictly to index.html and web/* assets.
        if clean_path in {"/", "/index.html"} or clean_path.startswith("/web/"):
            super().do_GET()
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        clean_path = self.path.split("?", 1)[0]
        if clean_path != "/api/command":
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(min(length, 16_384)).decode("utf-8")
            body = json.loads(raw) if raw else {}
            text = str(body.get("text", "")).strip()
            confirmed = bool(body.get("confirmed", False))
        except Exception:
            self._send_json({"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)
            return

        if not text:
            self._send_json({"error": "Empty command"}, status=HTTPStatus.BAD_REQUEST)
            return

        res = self.dispatcher.dispatch(
            text,
            engine="hud_bridge",
            stt_confidence=1.0,
            speak_reply=True,
            confirmed=confirmed,
        )
        self._send_json(
            {
                "reply": res.reply,
                "intent": res.intent,
                "confidence": res.confidence,
                "url": res.url,
                "needs_confirmation": res.needs_confirmation,
                "spoken_already": not self.dispatcher.speaker.muted,
            }
        )


def start_hud_server(
    dispatcher: CommandDispatcher,
    logger: logging.Logger,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = False,
) -> ThreadingHTTPServer | None:
    """Start the local HUD server in a background daemon thread."""
    handler = partial(_HudHandler, dispatcher=dispatcher, logger=logger)
    try:
        server = ThreadingHTTPServer((host, port), handler)
    except OSError as exc:
        logger.warning("Could not bind HUD bridge on %s:%d (%s)", host, port, exc)
        return None

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://{host}:{port}"
    logger.info("Futuristic HUD bridge active at %s", url)

    if open_browser and os.name == "nt":
        webbrowser.open(url)
    return server
