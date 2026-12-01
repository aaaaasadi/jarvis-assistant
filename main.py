"""Jarvis - Offline-first Windows Voice Assistant.

Supports:
- Voice mode with offline wake word ("Jarvis") + Vosk STT + conversation window
- Futuristic Web HUD + Windows Bridge (--ui)
- Text-input debug mode (--text) to test brain & actions without a microphone
- Microphone check (--check-mic) and one-time model setup (--setup-model)
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

from audio.mic import MicrophoneStream, calibrate_ambient_noise, run_mic_check
from audio.model_manager import ensure_vosk_model, load_vosk_model
from audio.stt import SpeechToText, capture_command_after_wake, record_until_silence
from audio.tts import VoiceSpeaker
from audio.wake_word import WakeWordDetector
from core.config import JarvisConfig, load_config
from core.dispatcher import CommandDispatcher
from core.logger import setup_logger
from core.state import AssistantMode, AssistantState
from ui.web_hud import start_hud_server


def run_text_debug_mode(config: JarvisConfig, logger: logging.Logger) -> int:
    """Run an interactive keyboard loop so you can test Jarvis without a mic."""
    speaker = VoiceSpeaker(rate=config.voice_speed, muted=True, logger=logger)
    dispatcher = CommandDispatcher(config=config, logger=logger, speaker=speaker)

    print("=== Jarvis Text Debug Mode ===")
    print("Type commands like 'jarvis open youtube', 'what is 25 times 14', or 'quit'.\n")

    while True:
        try:
            raw = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting text debug mode.")
            return 0

        if not raw:
            continue

        res = dispatcher.dispatch(raw, engine="text", stt_confidence=1.0, speak_reply=False)
        print(f"Jarvis> {res.reply}")
        if res.should_exit:
            return 0


def run_ui_mode(config: JarvisConfig, logger: logging.Logger) -> int:
    """Start the local Windows Bridge and open the futuristic Web HUD."""
    state = AssistantState(AssistantMode.IDLE_WAKE)
    speaker = VoiceSpeaker(rate=config.voice_speed, muted=False, logger=logger)
    dispatcher = CommandDispatcher(config=config, logger=logger, speaker=speaker, state=state)

    server = start_hud_server(dispatcher, logger, open_browser=True)
    if server is None:
        logger.error("Failed to start HUD bridge on http://127.0.0.1:8765")
        return 1

    print("Jarvis Futuristic HUD running at http://127.0.0.1:8765 (Ctrl+C to stop).")
    try:
        while not state.stop_event.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        logger.info("Stopping Jarvis HUD bridge.")
    finally:
        server.shutdown()
    return 0


def run_voice_mode(config: JarvisConfig, logger: logging.Logger) -> int:
    """Run the offline wake-word -> STT -> brain -> action -> TTS loop."""
    if config.privacy_mute:
        logger.info("Privacy mute is ON in config.json. Microphone will stay off.")
        return 0

    state = AssistantState(AssistantMode.IDLE_WAKE)
    speaker = VoiceSpeaker(rate=config.voice_speed, muted=False, logger=logger)
    dispatcher = CommandDispatcher(config=config, logger=logger, speaker=speaker, state=state)
    hud_server = start_hud_server(dispatcher, logger, open_browser=False)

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

    dictation_active = False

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
                "Ready! Speech threshold=%.0f. Say '%s' + command (Ctrl+C to quit).",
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
                if state.is_muted():
                    time.sleep(0.3)
                    continue

                state.mode = AssistantMode.IDLE_WAKE
                wake_event = wake_detector.listen_once(mic, stop_check=state.stop_event.is_set)
                if wake_event is None:
                    break

                # Process command + keep a 6-second follow-up conversation window
                follow_up = False
                while not state.stop_event.is_set():
                    state.mode = AssistantMode.LISTENING
                    if follow_up:
                        pcm = record_until_silence(
                            mic=mic,
                            speech_threshold=speech_threshold,
                            max_seconds=6.0,
                            silence_seconds=config.silence_timeout_seconds,
                            stop_check=state.stop_event.is_set,
                        )
                        stt_result = stt.transcribe(pcm) if pcm else None
                    else:
                        stt_result = capture_command_after_wake(
                            mic=mic,
                            wake_detection=wake_event,
                            stt=stt,
                            config=config,
                            speech_threshold=speech_threshold,
                            logger=logger,
                            stop_check=state.stop_event.is_set,
                        )

                    if not stt_result or not stt_result.text:
                        if not follow_up:
                            logger.info("Did not catch a command after wake word.")
                        break

                    if dictation_active and "stop dictation" not in stt_result.text.lower():
                        res = dispatcher.dispatch(
                            f"type {stt_result.text}",
                            engine=stt_result.engine,
                            stt_confidence=stt_result.confidence,
                            speak_reply=False,
                        )
                        print(f"Typed: {stt_result.text}")
                    else:
                        state.mode = AssistantMode.THINKING
                        res = dispatcher.dispatch(
                            stt_result.text,
                            engine=stt_result.engine,
                            stt_confidence=stt_result.confidence,
                            speak_reply=True,
                        )
                        print(f"Jarvis> {res.reply}")

                    if res.start_dictation:
                        dictation_active = True
                    if res.stop_dictation:
                        dictation_active = False
                    if res.should_exit:
                        state.request_stop()
                        break
                    if res.should_sleep:
                        break

                    follow_up = True
    except KeyboardInterrupt:
        logger.info("Stopping Jarvis (Ctrl+C).")
    finally:
        if hud_server is not None:
            hud_server.shutdown()
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Jarvis - Offline-first Windows Voice Assistant"
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        help="Start the local Windows Bridge and open the futuristic Web HUD.",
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
        if args.ui:
            return run_ui_mode(config, logger)
        if args.text:
            return run_text_debug_mode(config, logger)
        return run_voice_mode(config, logger)
    except Exception as exc:
        logger.exception("Fatal startup error: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
