"""Offline low-CPU wake-word detector using Vosk keyword grammar spotting.

Runs Vosk with a tiny 2-token grammar ('["jarvis", "[unk]"]') and skips
decoding during extended silence so idle CPU stays very low. Keeps a short
in-memory ring buffer so same-sentence commands like "Jarvis hello" are never
clipped.
"""

from __future__ import annotations

import json
import logging
import re
from collections import deque
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from audio.mic import MicrophoneStream, compute_rms

_PUNCT_RE = re.compile(r"[^\w\s']")
_SPACE_RE = re.compile(r"\s+")


def normalize_phrase(text: str) -> str:
    """Lowercase text and strip punctuation so matching is consistent."""
    cleaned = _PUNCT_RE.sub(" ", text.lower())
    return _SPACE_RE.sub(" ", cleaned).strip()


def contains_wake_word(
    text: str,
    wake_word: str = "jarvis",
    aliases: list[str] | None = None,
) -> bool:
    """Return True if normalized text contains the wake word or an alias."""
    norm = normalize_phrase(text)
    if not norm:
        return False

    targets = [normalize_phrase(wake_word)]
    if aliases:
        targets.extend(normalize_phrase(a) for a in aliases if a)

    tokens = norm.split()
    for target in targets:
        if not target:
            continue
        target_tokens = target.split()
        if len(target_tokens) == 1:
            if target_tokens[0] in tokens:
                return True
        elif re.search(rf"(?<!\w){re.escape(target)}(?!\w)", norm):
            return True
    return False


def strip_wake_word(
    text: str,
    wake_word: str = "jarvis",
    aliases: list[str] | None = None,
    fuzzy_first_word: bool = False,
) -> str:
    """Remove a leading wake word/alias (e.g. 'jarvis hello' -> 'hello')."""
    norm = normalize_phrase(text)
    if not norm:
        return ""

    wake_norm = normalize_phrase(wake_word)
    candidates: list[str] = []
    if aliases:
        candidates.extend(normalize_phrase(a) for a in aliases if a)
    candidates.append(wake_norm)

    # Check longest phrases first so 'hey jarvis' strips completely before 'jarvis'.
    candidates = sorted({c for c in candidates if c}, key=len, reverse=True)
    for phrase in candidates:
        if norm == phrase:
            return ""
        prefix = phrase + " "
        if norm.startswith(prefix):
            return norm[len(prefix) :].strip()

    # Handle rare split recognition like "jar vis hello" when wake word is jarvis.
    if wake_norm == "jarvis" and norm.startswith("jar vis"):
        return norm[len("jar vis") :].strip()

    # After the wake detector already fired, allow close first-word mishearings.
    if fuzzy_first_word:
        parts = norm.split(maxsplit=1)
        first = parts[0]
        if SequenceMatcher(None, first, wake_norm).ratio() >= 0.80:
            return parts[1].strip() if len(parts) > 1 else ""

    return norm


@dataclass
class WakeDetection:
    """Audio captured right around the wake word in RAM (never written to disk)."""

    utterance_chunks: list[bytes]
    matched_text: str


class WakeWordDetector:
    """Always-listening offline wake-word detector."""

    def __init__(
        self,
        model: Any,
        wake_word: str = "jarvis",
        aliases: list[str] | None = None,
        sample_rate: int = 16000,
        speech_threshold: float = 250.0,
        logger: logging.Logger | None = None,
    ) -> None:
        import vosk

        self.model = model
        self.wake_word = normalize_phrase(wake_word) or "jarvis"
        self.aliases = [normalize_phrase(a) for a in (aliases or []) if normalize_phrase(a)]
        self.sample_rate = sample_rate
        self.speech_threshold = speech_threshold
        self.logger = logger

        # Small grammar keeps wake spotting fast and low-CPU.
        grammar_words = sorted({self.wake_word, *self.aliases})
        grammar_words.append("[unk]")
        self._grammar_json = json.dumps(grammar_words)
        self._vosk = vosk
        self._recognizer = self._new_recognizer()

        # Keep up to 2.5 seconds of recent PCM chunks in RAM (at 100 ms/chunk).
        self._pre_roll: deque[bytes] = deque(maxlen=25)
        self._silence_chunks = 0
        self._in_sleep_gate = False

    def _new_recognizer(self) -> Any:
        return self._vosk.KaldiRecognizer(self.model, self.sample_rate, self._grammar_json)

    def _reset_recognizer(self) -> None:
        try:
            self._recognizer.Reset()
        except AttributeError:
            self._recognizer = self._new_recognizer()

    def _extract_utterance_chunks(self) -> list[bytes]:
        """Slice pre_roll from just before the current spoken phrase started."""
        chunks = list(self._pre_roll)
        if not chunks:
            return []

        # Walk backward to find the onset of the current speech burst.
        start_idx = 0
        silent_run = 0
        for idx in range(len(chunks) - 1, -1, -1):
            if compute_rms(chunks[idx]) < self.speech_threshold:
                silent_run += 1
                if silent_run >= 4:
                    start_idx = max(0, idx + 2)
                    break
            else:
                silent_run = 0
        return chunks[start_idx:]

    def _build_detection(self, matched_text: str) -> WakeDetection:
        """Capture utterance audio, reset recognizer state, and return detection."""
        utterance_chunks = self._extract_utterance_chunks()
        self._reset_recognizer()
        self._pre_roll.clear()
        self._silence_chunks = 0
        self._in_sleep_gate = False
        if self.logger:
            self.logger.debug("Wake word matched in grammar stream: %r", matched_text)
        return WakeDetection(utterance_chunks=utterance_chunks, matched_text=matched_text)

    def listen_once(
        self,
        mic: MicrophoneStream,
        stop_check: Any = None,
        manual_trigger: Any = None,
    ) -> WakeDetection | None:
        """Block until the wake word is heard, manual_trigger fires, or stop_check is True."""
        while True:
            if stop_check and stop_check():
                return None
            if manual_trigger and manual_trigger.is_set():
                manual_trigger.clear()
                self._reset_recognizer()
                self._pre_roll.clear()
                self._silence_chunks = 0
                self._in_sleep_gate = False
                return WakeDetection(utterance_chunks=[], matched_text="__manual__")

            chunk = mic.read_chunk(timeout=0.3)
            if chunk is None:
                continue

            self._pre_roll.append(chunk)
            rms = compute_rms(chunk)

            if rms < self.speech_threshold:
                self._silence_chunks += 1
                if self._silence_chunks > 6:
                    if not self._in_sleep_gate:
                        # Flush final hypothesis once before entering low-CPU silence gate.
                        flushed = json.loads(self._recognizer.FinalResult()).get("text", "")
                        if contains_wake_word(flushed, self.wake_word, self.aliases):
                            return self._build_detection(flushed)
                        self._in_sleep_gate = True
                    continue
            else:
                if self._in_sleep_gate:
                    # Feed the 2 chunks right before speech onset so the first syllable isn't lost.
                    warmup_chunks = list(self._pre_roll)[-3:-1]
                    for warmup in warmup_chunks:
                        self._recognizer.AcceptWaveform(warmup)
                    self._in_sleep_gate = False
                self._silence_chunks = 0

            if self._recognizer.AcceptWaveform(chunk):
                text = json.loads(self._recognizer.Result()).get("text", "")
            else:
                text = json.loads(self._recognizer.PartialResult()).get("partial", "")

            if contains_wake_word(text, self.wake_word, self.aliases):
                return self._build_detection(text)
