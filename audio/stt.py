"""Speech-to-Text engine and post-wake command capture.

Primary engine: 100% offline Vosk recognizer with word confidence scores.
Optional fallback: free Google speech recognizer via SpeechRecognition ONLY
when offline confidence is low and an internet connection is available.
"""

from __future__ import annotations

import json
import logging
import socket
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from audio.mic import MicrophoneStream, compute_rms
from audio.wake_word import WakeDetection, strip_wake_word
from core.config import JarvisConfig


@dataclass
class STTResult:
    """Result from speech-to-text recognition."""

    text: str
    confidence: float
    engine: str


class SpeechToText:
    """Offline-first STT with optional free online fallback."""

    def __init__(
        self,
        model: Any,
        sample_rate: int = 16000,
        confidence_threshold: float = 0.65,
        fallback_online: bool = True,
        logger: logging.Logger | None = None,
    ) -> None:
        import vosk

        self._vosk = vosk
        self.model = model
        self.sample_rate = sample_rate
        self.confidence_threshold = confidence_threshold
        self.fallback_online = fallback_online
        self.logger = logger

    def transcribe_offline(self, pcm_bytes: bytes) -> STTResult:
        """Transcribe 16 kHz int16 mono PCM bytes completely offline using Vosk."""
        if not pcm_bytes:
            return STTResult(text="", confidence=0.0, engine="vosk")

        recognizer = self._vosk.KaldiRecognizer(self.model, self.sample_rate)
        recognizer.SetWords(True)

        # Feed in 4000-byte chunks to match Kaldi's streaming expectation.
        step = 4000
        for offset in range(0, len(pcm_bytes), step):
            recognizer.AcceptWaveform(pcm_bytes[offset : offset + step])

        payload = json.loads(recognizer.FinalResult())
        text = str(payload.get("text", "")).strip()
        words = payload.get("result") or []

        if words:
            confs = [float(w.get("conf", 0.0)) for w in words]
            confidence = sum(confs) / len(confs)
        elif text:
            confidence = 0.5
        else:
            confidence = 0.0

        return STTResult(text=text, confidence=confidence, engine="vosk")

    def _has_internet(self, timeout: float = 1.0) -> bool:
        """Quick TCP check before attempting optional online fallback."""
        try:
            with socket.create_connection(("www.google.com", 443), timeout=timeout):
                return True
        except OSError:
            return False

    def transcribe_google_fallback(self, pcm_bytes: bytes) -> STTResult | None:
        """Use Google's free web speech recognizer as a low-confidence fallback."""
        if not pcm_bytes or not self._has_internet():
            return None

        try:
            import speech_recognition as sr
        except ImportError:
            return None

        recognizer = sr.Recognizer()
        recognizer.operation_timeout = 4
        audio_data = sr.AudioData(pcm_bytes, self.sample_rate, 2)
        recognize_google = getattr(recognizer, "recognize_google", None)
        if recognize_google is None:
            return None

        try:
            raw_text = recognize_google(audio_data)
            text = raw_text.strip() if isinstance(raw_text, str) else ""
            if text:
                return STTResult(text=text, confidence=0.85, engine="google_fallback")
        except sr.UnknownValueError:
            return None
        except Exception as exc:
            if self.logger:
                self.logger.debug("Online STT fallback skipped: %s", exc)
        return None

    def transcribe(self, pcm_bytes: bytes) -> STTResult:
        """Transcribe offline first; fall back online only if needed and allowed."""
        offline = self.transcribe_offline(pcm_bytes)

        needs_fallback = (not offline.text) or (
            offline.confidence < self.confidence_threshold
        )
        if self.fallback_online and needs_fallback:
            online = self.transcribe_google_fallback(pcm_bytes)
            if online and online.text:
                return online

        return offline


def play_wake_beep(enabled: bool = True) -> None:
    """Play a short unobtrusive chime on Windows when ready for a command."""
    if not enabled:
        return
    try:
        import winsound

        winsound.Beep(880, 95)
    except Exception:
        # Never fail if a headless environment or audio driver blocks Beep.
        pass


def record_until_silence(
    mic: MicrophoneStream,
    speech_threshold: float,
    max_seconds: float = 6.0,
    silence_seconds: float = 1.2,
    initial_chunks: list[bytes] | None = None,
    stop_check: Any = None,
) -> bytes:
    """Record spoken audio until silence_seconds of quiet after speech, or max_seconds."""
    chunks: list[bytes] = list(initial_chunks or [])
    fallback_chunks: list[bytes] = []
    pre_speech: deque[bytes] = deque(maxlen=3)
    speech_started = bool(initial_chunks)

    start_time = time.monotonic()
    last_speech_time = start_time if speech_started else 0.0

    while True:
        if stop_check and stop_check():
            break
        now = time.monotonic()
        if now - start_time >= max_seconds:
            break

        chunk = mic.read_chunk(timeout=0.3)
        if chunk is None:
            continue

        rms = compute_rms(chunk)
        if not speech_started:
            fallback_chunks.append(chunk)

        if rms >= speech_threshold:
            if not speech_started:
                speech_started = True
                chunks.extend(pre_speech)
                pre_speech.clear()
            last_speech_time = time.monotonic()
            chunks.append(chunk)
        else:
            if speech_started:
                chunks.append(chunk)
                if time.monotonic() - last_speech_time >= silence_seconds:
                    break
            else:
                pre_speech.append(chunk)

    # If the user spoke softly below RMS threshold, still let Vosk decode what was heard.
    if not chunks and fallback_chunks:
        return b"".join(fallback_chunks)
    return b"".join(chunks)


def capture_command_after_wake(
    mic: MicrophoneStream,
    wake_detection: WakeDetection,
    stt: SpeechToText,
    config: JarvisConfig,
    speech_threshold: float,
    logger: logging.Logger | None = None,
    stop_check: Any = None,
) -> STTResult:
    """Capture a command whether spoken with the wake word or after a pause.

    Supports both:
    - Same sentence: "Jarvis hello" -> strips "jarvis" and returns "hello"
    - Wake then pause: "Jarvis" ... (beep) ... "hello" -> returns "hello"
    """
    def _strip(text: str, fuzzy: bool) -> str:
        return strip_wake_word(
            text,
            wake_word=config.wake_word,
            aliases=config.wake_word_aliases,
            fuzzy_first_word=fuzzy,
        )

    # Peek briefly (up to 300 ms) to see if the user is still speaking right after "Jarvis".
    peek_chunks: list[bytes] = []
    continuing_speech = False
    for _ in range(3):
        chunk = mic.read_chunk(timeout=0.15)
        if chunk:
            peek_chunks.append(chunk)
            if compute_rms(chunk) >= speech_threshold:
                continuing_speech = True

    if continuing_speech:
        # Case 1: User kept talking right after "Jarvis" (e.g. "Jarvis open youtube").
        pcm = record_until_silence(
            mic=mic,
            speech_threshold=speech_threshold,
            max_seconds=config.listen_timeout_seconds,
            silence_seconds=config.silence_timeout_seconds,
            initial_chunks=wake_detection.utterance_chunks + peek_chunks,
            stop_check=stop_check,
        )
        result = stt.transcribe(pcm)
        return STTResult(
            text=_strip(result.text, fuzzy=True),
            confidence=result.confidence,
            engine=result.engine,
        )

    # Case 2: User paused. Check quickly if a short command like "Jarvis hello" already finished.
    prefix_pcm = b"".join(wake_detection.utterance_chunks + peek_chunks)
    quick_result = stt.transcribe_offline(prefix_pcm)
    quick_cleaned = _strip(quick_result.text, fuzzy=True)
    if quick_cleaned:
        if (
            config.stt_fallback_online
            and quick_result.confidence < config.stt_confidence_threshold
        ):
            online = stt.transcribe_google_fallback(prefix_pcm)
            if online and online.text:
                online_cleaned = _strip(online.text, fuzzy=True)
                if online_cleaned:
                    return STTResult(
                        text=online_cleaned,
                        confidence=online.confidence,
                        engine=online.engine,
                    )
        return STTResult(
            text=quick_cleaned,
            confidence=quick_result.confidence,
            engine=quick_result.engine,
        )

    # Case 3: Only the wake word was spoken -> play beep and listen up to ~6 seconds.
    if logger:
        logger.info("Wake word heard; listening for command...")
    play_wake_beep(config.wake_beep)
    mic.drain()

    pcm = record_until_silence(
        mic=mic,
        speech_threshold=speech_threshold,
        max_seconds=config.listen_timeout_seconds,
        silence_seconds=config.silence_timeout_seconds,
        stop_check=stop_check,
    )
    if not pcm:
        return STTResult(text="", confidence=0.0, engine="none")

    result = stt.transcribe(pcm)
    return STTResult(
        text=_strip(result.text, fuzzy=False),
        confidence=result.confidence,
        engine=result.engine,
    )
