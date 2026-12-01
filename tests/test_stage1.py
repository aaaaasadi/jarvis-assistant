"""Unit tests for Stage 1 audio helpers, intent parsing, and safe command dispatch."""

from __future__ import annotations

import contextlib
import io
import logging
import tempfile
import unittest
from array import array
from pathlib import Path

from actions import register_all_actions
from audio.mic import compute_rms, downsample_pcm
from audio.stt import record_until_silence
from audio.tts import VoiceSpeaker
from audio.wake_word import contains_wake_word, normalize_phrase, strip_wake_word
from brain.intent import clean_utterance, parse_intent
from core.config import load_config
from core.dispatcher import CommandDispatcher
from core.registry import registry
from core.state import AssistantMode, AssistantState
from main import run_voice_mode


class JarvisCoreTests(unittest.TestCase):
    def test_wake_word_detection_and_stripping(self) -> None:
        aliases = ["hey jarvis", "ok jarvis"]
        self.assertTrue(contains_wake_word("Jarvis, hello!", "jarvis", aliases))
        self.assertTrue(contains_wake_word("hey jarvis open chrome", "jarvis", aliases))
        self.assertFalse(contains_wake_word("hello world", "jarvis", aliases))
        self.assertFalse(contains_wake_word("book assistant note", "jarvis", ["ok assistant"]))

        self.assertEqual(strip_wake_word("Jarvis hello", "jarvis", aliases), "hello")
        self.assertEqual(
            strip_wake_word("Hey Jarvis, open YouTube!", "jarvis", aliases),
            "open youtube",
        )
        self.assertEqual(strip_wake_word("jarvis", "jarvis", aliases), "")
        self.assertEqual(
            strip_wake_word("jarves hello", "jarvis", aliases, fuzzy_first_word=True),
            "hello",
        )

    def test_normalize_phrase(self) -> None:
        self.assertEqual(normalize_phrase("  Jarvis,  hello!! "), "jarvis hello")

    def test_compute_rms_and_downsample(self) -> None:
        silence = array("h", [0] * 160).tobytes()
        self.assertEqual(compute_rms(silence), 0.0)

        tone = array("h", [1000, -1000] * 80).tobytes()
        self.assertAlmostEqual(compute_rms(tone), 1000.0, places=2)

        src_48k = array("h", [500] * 480).tobytes()
        dst_16k = downsample_pcm(src_48k, src_rate=48000, dst_rate=16000)
        self.assertEqual(len(dst_16k), 160 * 2)

    def test_natural_intent_variants(self) -> None:
        register_all_actions()
        config = load_config()
        for phrase in [
            "open youtube",
            "can you pull up youtube for me",
            "jarvis launch youtube please",
        ]:
            match = parse_intent(phrase, config, registry)
            self.assertEqual(match.action, "open_website")
            self.assertEqual(match.target.lower(), "youtube")

        self.assertEqual(clean_utterance("Jarvis could you tell me the time please?"), "tell me the time")

        vol = parse_intent("jarvis set volume to sixty percent", config, registry)
        self.assertEqual(vol.action, "volume_set")
        self.assertEqual(vol.params["level"], 60)

    def test_safe_dispatch_and_confirmation_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text('{"confirm_dangerous_actions": true}', encoding="utf-8")
            config = load_config(cfg_path)

            logger = logging.getLogger("jarvis_dispatch_test")
            logger.handlers.clear()
            logger.addHandler(logging.NullHandler())

            speaker = VoiceSpeaker(muted=True, logger=logger)
            dispatcher = CommandDispatcher(config=config, logger=logger, speaker=speaker)

            calc = dispatcher.dispatch("what is 25 times 14", speak_reply=False)
            self.assertEqual(calc.intent, "calculate")
            self.assertIn("350", calc.reply)

            danger = dispatcher.dispatch("shutdown pc", speak_reply=False)
            self.assertTrue(danger.needs_confirmation)
            self.assertIn("Are you sure", danger.reply)

            cancelled = dispatcher.dispatch("no", speak_reply=False)
            self.assertEqual(cancelled.intent, "cancelled")

    def test_privacy_mute_skips_voice_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text('{"privacy_mute": true}', encoding="utf-8")
            config = load_config(cfg_path)
            logger = logging.getLogger("jarvis_mute_test")
            logger.handlers.clear()
            logger.addHandler(logging.NullHandler())
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(run_voice_mode(config, logger), 0)

    def test_state_turn_snapshot_and_quiet_record_fallback(self) -> None:
        state = AssistantState(AssistantMode.IDLE_WAKE)
        snap = state.record_turn("hello", "Hello. How can I help?", "greeting", 0.98, "vosk")
        self.assertEqual(snap.seq, 1)
        self.assertEqual(state.snapshot_turn()["heard"], "hello")

        class QuietMic:
            def __init__(self) -> None:
                self.items = [array("h", [12] * 160).tobytes(), array("h", [15] * 160).tobytes()]

            def read_chunk(self, timeout: float = 0.3) -> bytes | None:
                return self.items.pop(0) if self.items else None

        pcm = record_until_silence(QuietMic(), speech_threshold=45.0, max_seconds=0.15)  # type: ignore[arg-type]
        self.assertEqual(len(pcm), 640)


if __name__ == "__main__":
    unittest.main()
