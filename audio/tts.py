"""Offline text-to-speech (TTS) module for Windows 10/11.

Primary: pyttsx3 (uses Windows SAPI5 offline voices).
Fallback: Windows built-in System.Speech via PowerShell if pyttsx3 is missing.
"""

from __future__ import annotations

import logging
import subprocess
import threading
from typing import Any


class VoiceSpeaker:
    """Thread-safe offline voice speaker with mute and stop support."""

    def __init__(
        self,
        rate: int = 175,
        muted: bool = False,
        logger: logging.Logger | None = None,
    ) -> None:
        self.rate = rate
        self.muted = muted
        self.logger = logger
        self._lock = threading.Lock()
        self._engine: Any = None
        self._ps_proc: subprocess.Popen[str] | None = None
        self._last_spoken = ""

    @property
    def last_spoken(self) -> str:
        return self._last_spoken

    def _speak_pyttsx3(self, text: str) -> bool:
        try:
            import pyttsx3
        except ImportError:
            return False

        com_init = False
        try:
            import pythoncom

            pythoncom.CoInitialize()
            com_init = True
        except Exception:
            pass

        engine: Any = None
        try:
            # Clear pyttsx3's global cache so each thread creates a COM-safe instance.
            if hasattr(pyttsx3, "_activeEngines"):
                pyttsx3._activeEngines.pop(None, None)
            engine = pyttsx3.init()
            engine.setProperty("rate", self.rate)
            self._engine = engine
            engine.say(text)
            engine.runAndWait()
            return True
        except Exception as exc:
            if self.logger:
                self.logger.debug("pyttsx3 failed (%s); falling back to SAPI.", exc)
            return False
        finally:
            self._engine = None
            if hasattr(pyttsx3, "_activeEngines"):
                pyttsx3._activeEngines.pop(None, None)
            del engine
            if com_init:
                try:
                    import pythoncom

                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def _speak_windows_sapi(self, text: str) -> None:
        safe_text = text.replace("'", "''")
        ps_rate = max(-10, min(10, int((self.rate - 175) / 15)))
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {ps_rate}; "
            f"$s.Speak('{safe_text}')"
        )
        try:
            self._ps_proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            self._ps_proc.wait(timeout=20)
        except Exception as exc:
            if self.logger:
                self.logger.debug("Windows SAPI speech failed: %s", exc)
        finally:
            self._ps_proc = None

    def speak(self, text: str, async_mode: bool = False) -> None:
        """Speak text aloud offline unless muted."""
        cleaned = text.strip()
        if not cleaned:
            return
        self._last_spoken = cleaned
        if self.muted:
            return

        if async_mode:
            threading.Thread(
                target=self.speak,
                args=(cleaned, False),
                daemon=True,
            ).start()
            return

        with self._lock:
            if self.muted:
                return
            if not self._speak_pyttsx3(cleaned):
                self._speak_windows_sapi(cleaned)

    def stop(self) -> None:
        """Stop any currently playing speech."""
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass
        if self._ps_proc is not None and self._ps_proc.poll() is None:
            try:
                self._ps_proc.terminate()
            except Exception:
                pass
