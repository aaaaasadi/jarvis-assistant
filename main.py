"""Jarvis - Offline-first Windows Voice Assistant (Stage 1).

Stage 1 capabilities:
- Project configuration and interaction logging
- Windows microphone check and ambient noise calibration
- Low-CPU offline wake-word detection ("Jarvis")
- Offline speech-to-text (Vosk) with optional free Google fallback
- Text-input debug mode (--text) to test without a microphone
"""

from __future__ import annotations

import argparse
import logging
import sys

from audio.mic import MicrophoneStream, calibrate_ambient_noise, run_mic_check
from audio.model_manager import ensure_vosk_model, load_vosk_model
from audio.stt import SpeechToText, capture_command_after_wake
from audio.wake_word import WakeWordDetector, strip_wake_word
from core.config import JarvisConfig, load_config
from core.logger import log_interaction, setup_logger
from core.state import AssistantMode, AssistantState


def process_input_text(
    raw_text: str,
    config: JarvisConfig,
    logger: logging.Logger,
    engine: str = "text",
    confidence: float = 1.0,
    strip_wake: bool = True,
) -> str:
    """Normalize a heard/typed command and print/log it (Stage 1 output)."""
    cleaned = (
        strip_wake_word(
            raw_text,
            wake_word=config.wake_word,
            aliases=config.wake_word_aliases,
            fuzzy_first_word=False,
        )
        if strip_wake
        else raw_text.strip()
    )

    if not cleaned:
        log_interaction(
            logger=logger,
            heard=raw_text,
            intent="wake_only",
            confidence=confidence,
            result="No command after wake word",
            engine=engine,
        )
        return ""

    # Stage 1 goal: cleanly print what Jarvis heard (later stages route to brain/actions).
    print(cleaned)
    log_interaction(
        logger=logger,
        heard=cleaned,
        intent="stage1_print",
        confidence=confidence,
        result="printed",
        engine=engine,
    )
    return cleaned


def run_text_debug_mode(config: JarvisConfig, logger: logging.Logger) -> int:
    """Run an interactive keyboard loop so you can test Jarvis without a mic."""
    print("=== Jarvis Text Debug Mode (Stage 1) ===")
    print("Type commands like 'jarvis hello' or 'hello'. Type 'quit' to exit.\n")

    while True:
        try:
            raw = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting text debug mode.")
            return 0

        if not raw:
            continue
        if raw.lower() in {"quit", "exit"}:
            print("Goodbye.")
            return 0

        cleaned = process_input_text(raw, config, logger, engine="text", confidence=1.0)
        if not cleaned:
            print("Yes? (type a command after 'jarvis')")


def run_voice_mode(config: JarvisConfig, logger: logging.Logger) -> int:
    """Run the offline wake-word -> STT listening loop."""
    if config.privacy_mute:
        logger.info("Privacy mute is ON in config.json. Microphone will stay off.")
        return 0

    state = AssistantState(AssistantMode.IDLE_WAKE)
    model_path = ensure_vosk_model(
        config.resolve_path(config.vosk_model_path),
        config.vosk_model_url,
        logger=logger,
    )
    logger.info("Loading offline speech model...")
    model = load_vosk_model(model_path)

    stt = SpeechToText(
        model=model,
        sample_rate=config.sample_rate,
        confidence_threshold=config.stt_confidence_threshold,
        fallback_online=config.stt_fallback_online,
        logger=logger,
    )

    try:
        with MicrophoneStream(
            device=config.mic_device,
            target_rate=config.sample_rate,
            logger=logger,
        ) as mic:
            logger.info("Calibrating room noise (stay quiet for ~1 second)...")
            speech_threshold = calibrate_ambient_noise(
                mic,
                sensitivity=config.mic_sensitivity,
                min_rms=config.min_speech_rms,
            )
            logger.info(
                "Ready! Speech threshold=%.0f. Say '%s' + your command (Ctrl+C to quit).",
                speech_threshold,
                config.wake_word,
            )

            wake_detector = WakeWordDetector(
                model=model,
                wake_word=config.wake_word,
                aliases=config.wake_word_aliases,
                sample_rate=config.sample_rate,
                speech_threshold=speech_threshold,
                logger=logger,
            )

            while not state.stop_event.is_set():
                state.mode = AssistantMode.IDLE_WAKE
                wake_event = wake_detector.listen_once(
                    mic,
                    stop_check=state.stop_event.is_set,
                )
                if wake_event is None:
                    break

                state.mode = AssistantMode.LISTENING
                try:
                    stt_result = capture_command_after_wake(
                        mic=mic,
                        wake_detection=wake_event,
                        stt=stt,
                        config=config,
                        speech_threshold=speech_threshold,
                        logger=logger,
                        stop_check=state.stop_event.is_set,
                    )
                    if not stt_result.text:
                        logger.info("Did not catch a command after wake word.")
                        continue

                    process_input_text(
                        stt_result.text,
                        config,
                        logger,
                        engine=stt_result.engine,
                        confidence=stt_result.confidence,
                        strip_wake=False,
                    )
                except Exception as exc:
                    # Never crash the listener on a single utterance failure.
                    logger.exception("Error handling spoken utterance: %s", exc)
    except KeyboardInterrupt:
        logger.info("Stopping Jarvis (Ctrl+C).")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Jarvis - Offline-first Windows Voice Assistant (Stage 1)"
    )
    parser.add_argument(
        "--text",
        action="store_true",
        help="Run text-input debug mode instead of listening on the microphone.",
    )
    parser.add_argument(
        "--check-mic",
        action="store_true",
        help="List Windows microphones and run a 2.5-second live audio level check.",
    )
    parser.add_argument(
        "--setup-model",
        action="store_true",
        help="Download and verify the offline Vosk model without starting the listener.",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Optional path to a custom config.json file.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    config = load_config(args.config)
    logger = setup_logger(config.resolve_path(config.log_file))

    try:
        if args.check_mic:
            return run_mic_check(config)
        if args.setup_model:
            ensure_vosk_model(
                config.resolve_path(config.vosk_model_path),
                config.vosk_model_url,
                logger=logger,
            )
            return 0
        if args.text:
            return run_text_debug_mode(config, logger)
        return run_voice_mode(config, logger)
    except Exception as exc:
        logger.exception("Fatal startup error: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
