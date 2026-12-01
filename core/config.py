"""Configuration loader for Jarvis.

Reads settings from config.json and fills in safe defaults if any keys are
missing so the assistant never crashes on partial configs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Root folder of the project (one level above core/)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "wake_word": "jarvis",
    "wake_word_aliases": ["hey jarvis", "ok jarvis", "okay jarvis"],
    "mic_device": None,
    "sample_rate": 16000,
    "mic_sensitivity": 1.8,
    "min_speech_rms": 220,
    "listen_timeout_seconds": 6.0,
    "silence_timeout_seconds": 1.2,
    "wake_beep": True,
    "vosk_model_path": "models/vosk-model-small-en-us-0.15",
    "vosk_model_url": "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
    "stt_fallback_online": True,
    "stt_confidence_threshold": 0.65,
    "privacy_mute": False,
    "voice_speed": 175,
    "llm_enabled": False,
    "llm_model": "qwen2.5:1.5b",
    "confirm_dangerous_actions": True,
    "app_aliases": {},
    "website_shortcuts": {},
    "log_file": "data/jarvis.log",
}


@dataclass
class JarvisConfig:
    """Typed view over config.json settings."""

    wake_word: str = "jarvis"
    wake_word_aliases: list[str] = field(
        default_factory=lambda: ["hey jarvis", "ok jarvis", "okay jarvis"]
    )
    mic_device: int | str | None = None
    sample_rate: int = 16000
    mic_sensitivity: float = 1.8
    min_speech_rms: int = 220
    listen_timeout_seconds: float = 6.0
    silence_timeout_seconds: float = 1.2
    wake_beep: bool = True
    vosk_model_path: str = "models/vosk-model-small-en-us-0.15"
    vosk_model_url: str = (
        "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
    )
    stt_fallback_online: bool = True
    stt_confidence_threshold: float = 0.65
    privacy_mute: bool = False
    voice_speed: int = 175
    llm_enabled: bool = False
    llm_model: str = "qwen2.5:1.5b"
    confirm_dangerous_actions: bool = True
    app_aliases: dict[str, str] = field(default_factory=dict)
    website_shortcuts: dict[str, str] = field(default_factory=dict)
    log_file: str = "data/jarvis.log"

    def resolve_path(self, raw_path: str | Path) -> Path:
        """Resolve a path relative to the project root if it is not absolute."""
        path = Path(raw_path)
        return path if path.is_absolute() else PROJECT_ROOT / path


def load_config(config_path: str | Path | None = None) -> JarvisConfig:
    """Load config.json, merging with defaults for any missing fields."""
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    merged: dict[str, Any] = dict(DEFAULT_CONFIG)

    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            user_data = json.load(handle)
        if not isinstance(user_data, dict):
            raise ValueError(f"Expected JSON object in {path}")
        merged.update(user_data)

    return JarvisConfig(
        wake_word=str(merged["wake_word"]).strip().lower() or "jarvis",
        wake_word_aliases=[
            str(alias).strip().lower()
            for alias in merged.get("wake_word_aliases", [])
            if str(alias).strip()
        ],
        mic_device=merged.get("mic_device"),
        sample_rate=int(merged["sample_rate"]),
        mic_sensitivity=float(merged["mic_sensitivity"]),
        min_speech_rms=int(merged["min_speech_rms"]),
        listen_timeout_seconds=float(merged["listen_timeout_seconds"]),
        silence_timeout_seconds=float(merged["silence_timeout_seconds"]),
        wake_beep=bool(merged["wake_beep"]),
        vosk_model_path=str(merged["vosk_model_path"]),
        vosk_model_url=str(merged["vosk_model_url"]),
        stt_fallback_online=bool(merged["stt_fallback_online"]),
        stt_confidence_threshold=float(merged["stt_confidence_threshold"]),
        privacy_mute=bool(merged["privacy_mute"]),
        voice_speed=int(merged["voice_speed"]),
        llm_enabled=bool(merged["llm_enabled"]),
        llm_model=str(merged["llm_model"]),
        confirm_dangerous_actions=bool(merged["confirm_dangerous_actions"]),
        app_aliases={
            str(k).lower(): str(v)
            for k, v in dict(merged.get("app_aliases", {})).items()
        },
        website_shortcuts={
            str(k).lower(): str(v)
            for k, v in dict(merged.get("website_shortcuts", {})).items()
        },
        log_file=str(merged["log_file"]),
    )
