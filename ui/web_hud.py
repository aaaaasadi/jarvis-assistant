"""Local HTTP bridge serving the futuristic Web HUD on 127.0.0.1:8765.

Binds strictly to localhost (127.0.0.1) and adds CORS + Private Network Access
headers so both http://127.0.0.1:8765 and https://aaaaasadi.github.io/jarvis-assistant/
can communicate with the Windows voice loop and command dispatcher.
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
from typing import Any

from audio.model_manager import is_valid_vosk_model
from core.config import PROJECT_ROOT
from core.dispatcher import CommandDispatcher
from core.state import AssistantMode


def _collect_telemetry() -> dict[str, str]:
    info = {
        "os": f"Windows {platform.release()}",
        "cpu": "N/A",
        "ram": "N/A",
        "battery": "N/A",
    }
    try:
        import psutil

        info["cpu"] = f"{psutil.cpu_percent(interval=0.05):.0f}%"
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
            cfg = self.dispatcher.config
            model_ready = is_valid_vosk_model(cfg.resolve_path(cfg.vosk_model_path))
            self._send_json(
                {
                    "ok": True,
                    "mode": self.dispatcher.state.mode.value,
                    "voice_active": self.dispatcher.state.voice_active,
                    "model_ready": model_ready,
                    "muted": self.dispatcher.state.is_muted(),
                    "last_turn": self.dispatcher.state.snapshot_turn(),
                    "telemetry": _collect_telemetry(),
                }
            )
            return

        if clean_path in {"/", "/index.html"} or clean_path.startswith("/web/"):
            super().do_GET()
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(min(length, 16_384)).decode("utf-8")
        return json.loads(raw) if raw else {}

    def do_POST(self) -> None:
        clean_path = self.path.split("?", 1)[0]

        if clean_path == "/api/mute":
            try:
                body = self._read_json_body()
            except Exception:
                body = {}
            muted = bool(body.get("muted", not self.dispatcher.state.is_muted()))
            self.dispatcher.state.mode = AssistantMode.MUTED if muted else AssistantMode.IDLE_WAKE
            self.dispatcher.speaker.muted = muted
            if muted:
                self.dispatcher.speaker.stop()
            self._send_json({"ok": True, "muted": muted})
            return

        if clean_path == "/api/listen":
            state = self.dispatcher.state
            if state.is_muted():
                self._send_json(
                    {
                        "heard": "",
                        "reply": "Microphone is muted. Unmute first.",
                        "intent": "muted",
                        "confidence": 1.0,
                        "spoken_already": True,
                    }
                )
                return

            if not state.voice_active:
                self._send_json(
                    {
                        "heard": "",
                        "reply": "Windows offline voice engine is not active. Run 'python main.py --setup-model' then restart 'python main.py --ui'.",
                        "intent": "voice_unavailable",
                        "confidence": 0.0,
                        "spoken_already": False,
                    }
                )
                return

            state.listen_done.clear()
            state.listen_requested.set()
            finished = state.listen_done.wait(timeout=18.0)
            if not finished:
                self._send_json(
                    {
                        "heard": "",
                        "reply": "Voice capture timed out. Speak closer to your microphone or check Windows mic settings.",
                        "intent": "timeout",
                        "confidence": 0.0,
                        "spoken_already": True,
                    }
                )
                return

            turn = state.snapshot_turn()
            self._send_json(
                {
                    "seq": turn["seq"],
                    "heard": turn["heard"],
                    "reply": turn["reply"] or "I did not catch anything.",
                    "intent": turn["intent"] or "none",
                    "confidence": turn["confidence"],
                    "url": turn["url"],
                    "needs_confirmation": turn["needs_confirmation"],
                    "spoken_already": not self.dispatcher.speaker.muted,
                }
            )
            return

        if clean_path != "/api/command":
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return

        try:
            body = self._read_json_body()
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
        turn = self.dispatcher.state.record_turn(
            heard=text,
            reply=res.reply,
            intent=res.intent,
            confidence=res.confidence,
            engine="hud_bridge",
            url=res.url,
            needs_confirmation=res.needs_confirmation,
        )
        self._send_json(
            {
                "seq": turn.seq,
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
