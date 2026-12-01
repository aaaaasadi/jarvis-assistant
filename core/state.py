"""Thread-safe assistant state shared across audio, brain, and UI modules."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class AssistantMode(str, Enum):
    """High-level states for the assistant lifecycle."""

    IDLE_WAKE = "listening_wake"
    LISTENING = "listening_command"
    THINKING = "thinking"
    SPEAKING = "speaking"
    PAUSED = "paused"
    MUTED = "muted"


@dataclass
class TurnSnapshot:
    """Latest voice/text interaction visible to the Web HUD."""

    seq: int = 0
    heard: str = ""
    reply: str = ""
    intent: str = ""
    confidence: float = 0.0
    engine: str = ""
    url: str | None = None
    needs_confirmation: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "heard": self.heard,
            "reply": self.reply,
            "intent": self.intent,
            "confidence": self.confidence,
            "engine": self.engine,
            "url": self.url,
            "needs_confirmation": self.needs_confirmation,
        }


class AssistantState:
    """Thread-safe container for mode, latest turn snapshot, and mic triggers."""

    def __init__(self, initial_mode: AssistantMode = AssistantMode.IDLE_WAKE) -> None:
        self._lock = threading.Lock()
        self._mode = initial_mode
        self._last_turn = TurnSnapshot()
        self.voice_active = False
        self.stop_event = threading.Event()
        self.listen_requested = threading.Event()
        self.listen_done = threading.Event()

    @property
    def mode(self) -> AssistantMode:
        with self._lock:
            return self._mode

    @mode.setter
    def mode(self, new_mode: AssistantMode) -> None:
        with self._lock:
            self._mode = new_mode

    def is_muted(self) -> bool:
        return self.mode == AssistantMode.MUTED

    def record_turn(
        self,
        heard: str,
        reply: str,
        intent: str,
        confidence: float,
        engine: str,
        url: str | None = None,
        needs_confirmation: bool = False,
    ) -> TurnSnapshot:
        with self._lock:
            self._last_turn = TurnSnapshot(
                seq=self._last_turn.seq + 1,
                heard=heard,
                reply=reply,
                intent=intent,
                confidence=confidence,
                engine=engine,
                url=url,
                needs_confirmation=needs_confirmation,
            )
            return self._last_turn

    def snapshot_turn(self) -> dict[str, Any]:
        with self._lock:
            return self._last_turn.to_dict()

    def request_stop(self) -> None:
        self.stop_event.set()
