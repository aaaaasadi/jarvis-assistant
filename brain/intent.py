"""Layer 1 natural-language intent parser.

Turns natural spoken commands like:
  - "open youtube"
  - "can you pull up youtube for me"
  - "jarvis launch youtube please"
into a structured IntentMatch(action, target, params, confidence).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from brain.fuzzy import best_fuzzy_match
from core.config import JarvisConfig
from core.registry import CommandRegistry

_FILLER_PREFIX_RE = re.compile(
    r"^(?:hey\s+jarvis|ok\s+jarvis|okay\s+jarvis|jarvis|can\s+you|could\s+you|would\s+you|please|kindly)\b[\s,:-]*",
    re.IGNORECASE,
)
_FILLER_SUFFIX_RE = re.compile(
    r"[\s,]*(?:please|for\s+me|right\s+now|now)$",
    re.IGNORECASE,
)

_WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90, "hundred": 100,
}


@dataclass
class IntentMatch:
    """Structured output from the brain before action execution."""

    action: str
    target: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    suggestion: str | None = None


def clean_utterance(text: str) -> str:
    """Strip polite filler phrases so natural sentences reduce cleanly."""
    cleaned = text.strip().rstrip("?.! ").strip()
    for _ in range(4):
        updated = _FILLER_PREFIX_RE.sub("", cleaned).strip()
        updated = _FILLER_SUFFIX_RE.sub("", updated).strip().rstrip("?.! ").strip()
        if updated == cleaned:
            break
        cleaned = updated
    return cleaned


def extract_number(text: str) -> int | None:
    """Extract an integer or spoken English number (0..100+) from text."""
    digit_match = re.search(r"\b(\d+)\b", text)
    if digit_match:
        return int(digit_match.group(1))

    tokens = re.findall(r"[a-z]+", text.lower())
    total = 0
    found = False
    for tok in tokens:
        if tok in _WORD_NUMBERS:
            found = True
            val = _WORD_NUMBERS[tok]
            if val == 100 and total > 0:
                total *= 100
            else:
                total += val
    return total if found else None


def parse_duration_seconds(text: str) -> int | None:
    """Parse spoken or numeric durations like '10 minutes' or '30 seconds'."""
    m = re.search(
        r"(\d+|[a-z]+)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b",
        text,
        re.IGNORECASE,
    )
    if not m:
        return None
    raw_num = m.group(1)
    num = int(raw_num) if raw_num.isdigit() else extract_number(raw_num)
    if num is None or num <= 0:
        return None
    unit = m.group(2).lower()
    if unit.startswith("h"):
        return num * 3600
    if unit.startswith("m"):
        return num * 60
    return num


def parse_intent(
    raw_text: str,
    config: JarvisConfig,
    registry: CommandRegistry,
) -> IntentMatch:
    """Parse natural text into a whitelisted IntentMatch."""
    cleaned = clean_utterance(raw_text)
    lower = cleaned.lower()
    if not lower:
        return IntentMatch(action="unknown", target="", confidence=0.0)

    # 1. Meta & small talk
    if lower in {"yes", "yeah", "yep", "confirm", "sure", "do it"}:
        return IntentMatch(action="confirm_yes", confidence=0.99)
    if lower in {"no", "nope", "cancel", "never mind", "nevermind"}:
        return IntentMatch(action="confirm_no", confidence=0.99)
    if re.match(r"^(hi|hello|hey|good morning|good afternoon|good evening)\b", lower):
        return IntentMatch(action="greeting", confidence=0.98)
    if "how are you" in lower:
        return IntentMatch(action="smalltalk_status", confidence=0.96)
    if "thank" in lower:
        return IntentMatch(action="smalltalk_thanks", confidence=0.96)
    if lower in {"help", "what can you do", "commands", "list commands"}:
        return IntentMatch(action="help", confidence=0.98)
    if lower in {"repeat", "repeat that", "say that again"}:
        return IntentMatch(action="repeat", confidence=0.96)
    if lower in {"stop talking", "be quiet", "shut up", "silence"}:
        return IntentMatch(action="stop_talking", confidence=0.98)
    if lower in {"mute yourself", "privacy mute", "mute mic", "pause listening"}:
        return IntentMatch(action="mute_mic", confidence=0.98)
    if lower in {"resume", "unmute", "start listening"}:
        return IntentMatch(action="unmute_mic", confidence=0.98)
    if lower in {"sleep", "go to sleep"}:
        return IntentMatch(action="assistant_sleep", confidence=0.96)
    if lower in {"exit", "quit", "exit jarvis", "quit jarvis", "goodbye"}:
        return IntentMatch(action="exit_jarvis", confidence=0.98)

    # 2. Dictation & keyboard/mouse input
    if "start dictation" in lower or lower == "dictation mode":
        return IntentMatch(action="start_dictation", confidence=0.96)
    if "stop dictation" in lower:
        return IntentMatch(action="stop_dictation", confidence=0.96)
    m = re.match(r"^type\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="type_text", target=m.group(1).strip(), confidence=0.95)
    m = re.match(r"^press\s+(.+)$", lower)
    if m:
        return IntentMatch(action="press_key", target=m.group(1).strip(), confidence=0.95)
    for phrase, shortcut in [
        ("copy", "copy"),
        ("paste", "paste"),
        ("cut", "cut"),
        ("undo", "undo"),
        ("redo", "redo"),
        ("select all", "select_all"),
        ("save", "save"),
        ("new tab", "new_tab"),
        ("close tab", "close_tab"),
        ("refresh", "refresh"),
        ("find on page", "find"),
    ]:
        if lower == phrase or lower == f"press {phrase}":
            return IntentMatch(action="hotkey", target=shortcut, confidence=0.95)
    if "scroll up" in lower:
        return IntentMatch(action="mouse_scroll", target="up", confidence=0.94)
    if "scroll down" in lower:
        return IntentMatch(action="mouse_scroll", target="down", confidence=0.94)
    if "double click" in lower:
        return IntentMatch(action="mouse_click", target="double", confidence=0.95)
    if "right click" in lower:
        return IntentMatch(action="mouse_click", target="right", confidence=0.95)
    if lower in {"click", "left click"}:
        return IntentMatch(action="mouse_click", target="left", confidence=0.95)

    # 3. Productivity: timers, reminders, focus, notes, todo, clipboard
    if "focus" in lower or "pomodoro" in lower:
        secs = parse_duration_seconds(lower) or 25 * 60
        return IntentMatch(action="focus_mode", params={"seconds": secs}, confidence=0.94)
    m = re.match(r"^remind me in (.+?) to (.+)$", cleaned, re.IGNORECASE)
    if m:
        secs = parse_duration_seconds(m.group(1))
        if secs:
            return IntentMatch(
                action="set_reminder",
                target=m.group(2).strip(),
                params={"seconds": secs},
                confidence=0.95,
            )
    if "timer" in lower or "alarm" in lower:
        secs = parse_duration_seconds(lower)
        if secs:
            return IntentMatch(action="set_timer", params={"seconds": secs}, confidence=0.94)
    m = re.match(r"^(?:take a note|add note|note)\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="add_note", target=m.group(1).strip(), confidence=0.95)
    if lower in {"read my notes", "read notes", "list notes", "show notes"}:
        return IntentMatch(action="read_notes", confidence=0.96)
    m = re.match(r"^(?:add to-?do|add task|to-?do)\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="add_todo", target=m.group(1).strip(), confidence=0.95)
    if lower in {"list todos", "list to-dos", "read todos", "show todos", "to-do list"}:
        return IntentMatch(action="list_todos", confidence=0.96)
    m = re.match(r"^(?:remove|delete|complete)\s+(?:to-?do|task)\s+(.+)$", lower)
    if m:
        return IntentMatch(action="remove_todo", target=m.group(1).strip(), confidence=0.93)
    if "clipboard" in lower or "what did i copy" in lower:
        return IntentMatch(action="read_clipboard", confidence=0.95)

    # 4. System control (volume, brightness, power, battery, stats, screenshots)
    if any(k in lower for k in ["mute volume", "mute sound", "mute audio"]):
        return IntentMatch(action="volume_mute", target="mute", confidence=0.96)
    if any(k in lower for k in ["unmute volume", "unmute sound", "unmute audio"]):
        return IntentMatch(action="volume_mute", target="unmute", confidence=0.96)
    if "volume" in lower:
        num = extract_number(lower)
        if num is not None:
            return IntentMatch(
                action="volume_set",
                params={"level": max(0, min(100, num))},
                confidence=0.95,
            )
        if any(w in lower for w in ["up", "increase", "raise", "louder", "higher"]):
            return IntentMatch(action="volume_step", target="up", confidence=0.94)
        if any(w in lower for w in ["down", "decrease", "lower", "quieter"]):
            return IntentMatch(action="volume_step", target="down", confidence=0.94)
    if "brightness" in lower:
        num = extract_number(lower)
        if num is not None:
            return IntentMatch(
                action="brightness_set",
                params={"level": max(0, min(100, num))},
                confidence=0.95,
            )
        if any(w in lower for w in ["up", "increase", "raise", "brighter", "higher"]):
            return IntentMatch(action="brightness_step", target="up", confidence=0.94)
        if any(w in lower for w in ["down", "decrease", "lower", "dimmer", "dim"]):
            return IntentMatch(action="brightness_step", target="down", confidence=0.94)

    if "screenshot" in lower or "screen shot" in lower:
        mode = "window" if "window" in lower else "full"
        return IntentMatch(action="take_screenshot", target=mode, confidence=0.96)
    if "battery" in lower or "charging" in lower:
        return IntentMatch(action="battery_status", confidence=0.96)
    if any(k in lower for k in ["tell me about my system", "system info", "system status", "cpu usage", "ram usage", "memory usage", "disk usage"]):
        return IntentMatch(action="system_stats", confidence=0.95)
    if "ip address" in lower or "my ip" in lower:
        return IntentMatch(action="network_info", target="ip", confidence=0.95)
    if "wi-fi name" in lower or "wifi name" in lower or "network name" in lower:
        return IntentMatch(action="network_info", target="wifi", confidence=0.95)
    if "wi-fi" in lower or "wifi" in lower:
        state_val = "off" if "off" in lower or "disable" in lower else "on"
        return IntentMatch(action="wifi_toggle", target=state_val, confidence=0.9)
    if "bluetooth" in lower:
        return IntentMatch(action="open_settings", target="bluetooth", confidence=0.9)
    if "airplane" in lower:
        return IntentMatch(action="open_settings", target="airplane", confidence=0.9)
    if "dark mode" in lower or "light mode" in lower:
        return IntentMatch(action="toggle_dark_mode", confidence=0.92)
    if "night light" in lower:
        return IntentMatch(action="open_settings", target="nightlight", confidence=0.9)
    if "empty recycle bin" in lower or "clear recycle bin" in lower:
        return IntentMatch(action="empty_recycle_bin", confidence=0.96)
    if "task manager" in lower:
        return IntentMatch(action="open_app", target="task manager", confidence=0.96)
    if lower in {"lock", "lock screen", "lock laptop", "lock pc", "lock computer"}:
        return IntentMatch(action="power_action", target="lock", confidence=0.96)
    if lower in {"sleep laptop", "sleep pc", "put computer to sleep"}:
        return IntentMatch(action="power_action", target="sleep", confidence=0.94)
    if lower in {"hibernate", "hibernate pc"}:
        return IntentMatch(action="power_action", target="hibernate", confidence=0.95)
    if lower in {"restart", "restart pc", "restart laptop", "reboot"}:
        return IntentMatch(action="power_action", target="restart", confidence=0.96)
    if lower in {"shutdown", "shut down", "shut down pc", "power off"}:
        return IntentMatch(action="power_action", target="shutdown", confidence=0.96)
    if lower in {"sign out", "log out", "log off"}:
        return IntentMatch(action="power_action", target="sign_out", confidence=0.96)

    # 5. Window controls
    if "show desktop" in lower or "minimize all" in lower:
        return IntentMatch(action="window_control", target="desktop", confidence=0.95)
    if "snap left" in lower:
        return IntentMatch(action="window_control", target="snap_left", confidence=0.95)
    if "snap right" in lower:
        return IntentMatch(action="window_control", target="snap_right", confidence=0.95)
    if "switch window" in lower or "next window" in lower:
        return IntentMatch(action="window_control", target="switch", confidence=0.94)
    if lower in {"minimize", "minimize window"}:
        return IntentMatch(action="window_control", target="minimize", confidence=0.94)
    if lower in {"maximize", "maximize window"}:
        return IntentMatch(action="window_control", target="maximize", confidence=0.94)
    if "close all apps" in lower:
        return IntentMatch(action="close_all_apps", confidence=0.95)
    m = re.match(r"^close\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="close_app", target=m.group(1).strip(), confidence=0.92)

    # 6. Files and folders
    for folder in ("downloads", "documents", "desktop", "pictures"):
        if re.match(rf"^(?:open|show)\s+(?:my\s+)?{folder}(?:\s+folder)?$", lower):
            return IntentMatch(action="open_folder", target=folder, confidence=0.96)
    m = re.match(r"^(?:find file|search file|locate file)\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="find_file", target=m.group(1).strip(), confidence=0.94)
    m = re.match(r"^create folder\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="create_folder", target=m.group(1).strip(), confidence=0.94)
    m = re.match(r"^create (?:text )?file\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="create_file", target=m.group(1).strip(), confidence=0.94)
    m = re.match(r"^(?:delete|remove)\s+file\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="delete_file", target=m.group(1).strip(), confidence=0.94)

    # 7. Web & YouTube & Wikipedia
    m = re.match(r"^(?:search|find)\s+(.+?)\s+on youtube$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="youtube_search", target=m.group(1).strip(), confidence=0.95)
    m = re.match(r"^play\s+(.+?)(?:\s+on youtube)?$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="youtube_play", target=m.group(1).strip(), confidence=0.92)
    m = re.match(r"^(?:search|google|look up)\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="web_search", target=m.group(1).strip(), confidence=0.93)
    m = re.match(r"^(?:who is|what is|tell me about)\s+(.+)$", cleaned, re.IGNORECASE)
    if m:
        candidate = m.group(1).strip()
        if any(op in candidate.lower() for op in ["+", "-", "*", "/", "times", "plus", "minus", "divided"]):
            return IntentMatch(action="calculate", target=candidate, confidence=0.93)
        return IntentMatch(action="wikipedia_summary", target=candidate, confidence=0.90)

    # 8. Open websites or apps (matches "open youtube", "pull up youtube", "launch chrome", etc.)
    m = re.match(
        r"^(?:open|launch|start|run|pull up|go to)\s+(.+)$",
        cleaned,
        re.IGNORECASE,
    )
    if m:
        target = m.group(1).strip()
        t_low = target.lower()
        if t_low in config.website_shortcuts or re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", t_low):
            return IntentMatch(action="open_website", target=target, confidence=0.96)
        return IntentMatch(action="open_app", target=target, confidence=0.93)

    # 9. Info: time, date, weather, news, math, conversion, jokes
    if lower in {"time", "what time is it", "current time", "what is the time", "what's the time", "tell me the time"}:
        return IntentMatch(action="current_time", confidence=0.97)
    if any(k in lower for k in ["what is the date", "what's the date", "today's date", "tell me the date", "what day is it", "date today"]) or lower == "date":
        return IntentMatch(action="current_date", confidence=0.97)
    m = re.match(r"^(?:weather|forecast)(?:\s+(?:in|for|at)\s+(.+))?$", cleaned, re.IGNORECASE)
    if m:
        return IntentMatch(action="weather", target=(m.group(1) or "").strip(), confidence=0.94)
    if "news" in lower or "headlines" in lower:
        return IntentMatch(action="news_headlines", confidence=0.93)
    if "joke" in lower:
        return IntentMatch(action="tell_joke", confidence=0.96)
    if re.search(r"\b\d+\s*[a-z]+\s+(?:to|in|into)\s+[a-z]+\b", lower):
        return IntentMatch(action="unit_convert", target=cleaned, confidence=0.92)
    if re.search(r"\d", lower) and any(op in lower for op in ["+", "-", "*", "/", "times", "plus", "minus", "divided", "calculate", "square root"]):
        return IntentMatch(action="calculate", target=cleaned, confidence=0.92)

    # 10. Fuzzy trigger fallback across all registered commands
    trigger_map: dict[str, str] = {}
    for spec in registry.all_commands():
        for trig in spec.triggers:
            trigger_map[trig.lower()] = spec.name

    best_trig, score = best_fuzzy_match(lower, trigger_map.keys(), min_score=58.0)
    if best_trig is not None:
        return IntentMatch(
            action=trigger_map[best_trig],
            target=cleaned,
            confidence=round(score / 100.0, 2),
            suggestion=best_trig if score < 76.0 else None,
        )

    return IntentMatch(action="unknown", target=cleaned, confidence=0.2)
