"""Stage 1 unit tests that run without a microphone or downloaded model."""

from __future__ import annotations

import contextlib
import io
import logging
import tempfile
import unittest
from array import array
from pathlib import Path

from audio.mic import compute_rms, downsample_pcm
from audio.wake_word import contains_wake_word, normalize_phrase, strip_wake_word
from core.config import load_config
from main import process_input_text, run_voice_mode


class Stage1Tests(unittest.TestCase):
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

        # Downsampling 48 kHz (480 samples) -> 16 kHz should yield 160 samples.
        src_48k = array("h", [500] * 480).tobytes()
        dst_16k = downsample_pcm(src_48k, src_rate=48000, dst_rate=16000)
        self.assertEqual(len(dst_16k), 160 * 2)

    def test_load_config_and_text_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text('{"wake_word": "Jarvis"}', encoding="utf-8")
            config = load_config(cfg_path)
            self.assertEqual(config.wake_word, "jarvis")

            logger = logging.getLogger("jarvis_test")
            logger.handlers.clear()
            logger.addHandler(logging.NullHandler())

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                result = process_input_text("jarvis hello", config, logger)
            self.assertEqual(result, "hello")
            self.assertEqual(buf.getvalue().strip(), "hello")

    def test_privacy_mute_skips_voice_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text('{"privacy_mute": true}', encoding="utf-8")
            config = load_config(cfg_path)
            logger = logging.getLogger("jarvis_mute_test")
            logger.handlers.clear()
            logger.addHandler(logging.NullHandler())
            self.assertEqual(run_voice_mode(config, logger), 0)


if __name__ == "__main__":
    unittest.main()
