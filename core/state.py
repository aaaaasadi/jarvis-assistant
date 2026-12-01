"""Thread-safe assistant state shared across audio, brain, and UI modules."""

from __future__ import annotations

import threading
from enum import Enum


class AssistantMode(str, Enum):
    """High-level states for the assistant lifecycle."""

    IDLE_WAKE = "listening_wake"
    LISTENING = "listening_command"
    THINKING = "thinking"
    SPEAKING = "speaking"
    PAUSED = "paused"
    MUTED = "muted"


class AssistantState:
    """Thread-safe container for current mode and shutdown signaling."""

    def __init__(self, initial_mode: AssistantMode = AssistantMode.IDLE_WAKE) -> None:
        self._lock = threading.Lock()
        self._mode = initial_mode
        self.stop_event = threading.Event()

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

    def request_stop(self) -> None:
        self.stop_event.set()
