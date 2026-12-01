"""Central safe command dispatcher shared by voice mode, text mode, and the web HUD."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from actions import register_all_actions
from audio.tts import VoiceSpeaker
from brain.intent import IntentMatch, parse_intent
from brain.llm_optional import parse_with_ollama
from core.config import JarvisConfig
from core.logger import log_interaction
from core.registry import ActionResult, registry
from core.state import AssistantMode, AssistantState


@dataclass
class DispatchResponse:
    """Result returned by dispatching one user command."""

    reply: str
    intent: str
    confidence: float
    url: str | None = None
    needs_confirmation: bool = False
    should_exit: bool = False
    should_sleep: bool = False
    start_dictation: bool = False
    stop_dictation: bool = False


class CommandDispatcher:
    """Routes parsed intents safely through confirmation gates and registered handlers."""

    def __init__(
        self,
        config: JarvisConfig,
        logger: logging.Logger,
        speaker: VoiceSpeaker | None = None,
        state: AssistantState | None = None,
    ) -> None:
        register_all_actions()
        self.config = config
        self.logger = logger
        self.speaker = speaker or VoiceSpeaker(rate=config.voice_speed, logger=logger)
        self.state = state or AssistantState()
        self._pending_match: IntentMatch | None = None
        self._last_reply = ""

    def dispatch(
        self,
        raw_text: str,
        engine: str = "text",
        stt_confidence: float = 1.0,
        speak_reply: bool = True,
        confirmed: bool = False,
    ) -> DispatchResponse:
        """Parse and execute a command safely, never crashing on unexpected failures."""
        try:
            response = self._dispatch_inner(raw_text, confirmed=confirmed)
        except Exception as exc:
            self.logger.exception("Command execution error: %s", exc)
            response = DispatchResponse(
                reply="Something went wrong running that command.",
                intent="error",
                confidence=0.0,
            )

        if response.reply and response.intent != "repeat":
            self._last_reply = response.reply

        log_interaction(
            logger=self.logger,
            heard=raw_text,
            intent=response.intent,
            confidence=min(stt_confidence, response.confidence) if response.confidence else stt_confidence,
            result=response.reply,
            engine=engine,
        )

        if speak_reply and response.reply and response.intent != "stop_talking":
            self.speaker.speak(response.reply, async_mode=True)

        return response

    def _dispatch_inner(self, raw_text: str, confirmed: bool = False) -> DispatchResponse:
        match = parse_intent(raw_text, self.config, registry)

        # Optional Layer 2 local LLM only when Layer 1 confidence is low
        if match.action == "unknown" and self.config.llm_enabled:
            llm_out = parse_with_ollama(
                raw_text,
                allowed_actions=registry.allowed_names(),
                model=self.config.llm_model,
                logger=self.logger,
            )
            if llm_out and llm_out["action"] != "unknown":
                match = IntentMatch(
                    action=llm_out["action"],
                    target=llm_out["target"],
                    params=llm_out["params"],
                    confidence=0.72,
                )

        # Pending dangerous-action confirmation flow
        if self._pending_match is not None:
            if match.action == "confirm_yes" or confirmed:
                pending = self._pending_match
                self._pending_match = None
                return self._execute_spec(pending)
            if match.action == "confirm_no":
                self._pending_match = None
                return DispatchResponse(reply="Cancelled.", intent="cancelled", confidence=1.0)
            self._pending_match = None

        # Built-in assistant meta responses
        meta_replies = {
            "greeting": "Hello. How can I help?",
            "smalltalk_status": "All systems are running smoothly.",
            "smalltalk_thanks": "You are welcome.",
            "help": "I support " + ", ".join(registry.categories()) + " commands.",
            "repeat": self._last_reply or "I have not said anything yet.",
        }
        if match.action in meta_replies:
            return DispatchResponse(
                reply=meta_replies[match.action],
                intent=match.action,
                confidence=match.confidence,
            )

        if match.action == "stop_talking":
            self.speaker.stop()
            return DispatchResponse(reply="Stopped talking.", intent="stop_talking", confidence=1.0)
        if match.action == "mute_mic":
            self.state.mode = AssistantMode.MUTED
            self.speaker.muted = True
            return DispatchResponse(reply="Privacy mute enabled.", intent="mute_mic", confidence=1.0)
        if match.action == "unmute_mic":
            self.state.mode = AssistantMode.IDLE_WAKE
            self.speaker.muted = False
            return DispatchResponse(reply="Listening resumed.", intent="unmute_mic", confidence=1.0)
        if match.action == "assistant_sleep":
            return DispatchResponse(reply="Going back to sleep.", intent="sleep", confidence=1.0, should_sleep=True)
        if match.action == "exit_jarvis":
            return DispatchResponse(reply="Shutting down Jarvis. Goodbye.", intent="exit", confidence=1.0, should_exit=True)
        if match.action == "start_dictation":
            return DispatchResponse(reply="Dictation started. Say stop dictation when done.", intent="start_dictation", confidence=0.96, start_dictation=True)
        if match.action == "stop_dictation":
            return DispatchResponse(reply="Dictation stopped.", intent="stop_dictation", confidence=0.96, stop_dictation=True)

        if match.suggestion and match.confidence < 0.72:
            return DispatchResponse(
                reply=f"Did you mean {match.suggestion}?",
                intent="clarify",
                confidence=match.confidence,
            )

        spec = registry.get(match.action)
        if not spec:
            return DispatchResponse(
                reply="I don't know that yet.",
                intent="unknown",
                confidence=match.confidence,
            )

        if spec.dangerous and self.config.confirm_dangerous_actions and not confirmed:
            self._pending_match = match
            return DispatchResponse(
                reply="Are you sure? Say yes or no.",
                intent=spec.name,
                confidence=match.confidence,
                needs_confirmation=True,
            )

        return self._execute_spec(match)

    def _execute_spec(self, match: IntentMatch) -> DispatchResponse:
        spec = registry.get(match.action)
        if not spec:
            return DispatchResponse(reply="I don't know that yet.", intent="unknown", confidence=0.0)

        raw_res = spec.handler(
            target=match.target,
            params=match.params,
            config=self.config,
            speaker=self.speaker,
        )
        if isinstance(raw_res, ActionResult):
            return DispatchResponse(
                reply=raw_res.reply,
                intent=spec.name,
                confidence=match.confidence,
                url=raw_res.url,
            )
        return DispatchResponse(reply=str(raw_res), intent=spec.name, confidence=match.confidence)
