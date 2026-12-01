"""Keyboard typing, common shortcuts, and mouse control actions."""

from __future__ import annotations

from typing import Any

from core.registry import ActionResult, register_command


def _require_pyautogui() -> Any:
    import pyautogui

    pyautogui.FAILSAFE = True
    return pyautogui


@register_command(
    name="type_text",
    category="Input",
    description="Type spoken text into the active window.",
    triggers=["type hello world"],
)
def handle_type_text(target: str, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("What should I type?")
    try:
        pg = _require_pyautogui()
    except ImportError:
        return ActionResult("Typing requires 'pyautogui'. Run: pip install -r requirements.txt")

    pg.write(target, interval=0.01)
    return ActionResult(f"Typed: {target}")


@register_command(
    name="press_key",
    category="Input",
    description="Press a single keyboard key such as enter, escape, or tab.",
    triggers=["press enter", "press escape", "press tab"],
)
def handle_press_key(target: str, **_kwargs: Any) -> ActionResult:
    allowed = {
        "enter": "enter", "return": "enter", "escape": "esc", "esc": "esc",
        "tab": "tab", "space": "space", "backspace": "backspace", "delete": "delete",
        "up": "up", "down": "down", "left": "left", "right": "right",
    }
    key = allowed.get(target.strip().lower())
    if not key:
        return ActionResult(f"Key '{target}' is not in the safe key list.")
    try:
        pg = _require_pyautogui()
    except ImportError:
        return ActionResult("Key control requires 'pyautogui'.")
    pg.press(key)
    return ActionResult(f"Pressed {key}.")


@register_command(
    name="hotkey",
    category="Input",
    description="Trigger common Ctrl shortcuts (copy, paste, undo, save, tabs).",
    triggers=["copy", "paste", "undo", "save", "new tab", "close tab", "refresh"],
)
def handle_hotkey(target: str, **_kwargs: Any) -> ActionResult:
    shortcuts = {
        "copy": ("ctrl", "c"),
        "paste": ("ctrl", "v"),
        "cut": ("ctrl", "x"),
        "undo": ("ctrl", "z"),
        "redo": ("ctrl", "y"),
        "select_all": ("ctrl", "a"),
        "save": ("ctrl", "s"),
        "new_tab": ("ctrl", "t"),
        "close_tab": ("ctrl", "w"),
        "refresh": ("ctrl", "r"),
        "find": ("ctrl", "f"),
    }
    keys = shortcuts.get(target)
    if not keys:
        return ActionResult("Unknown shortcut.")
    try:
        pg = _require_pyautogui()
    except ImportError:
        return ActionResult("Shortcuts require 'pyautogui'.")
    pg.hotkey(*keys)
    return ActionResult(f"Executed {target.replace('_', ' ')}.")


@register_command(
    name="mouse_scroll",
    category="Input",
    description="Scroll up or down at the mouse cursor.",
    triggers=["scroll up", "scroll down"],
)
def handle_mouse_scroll(target: str, **_kwargs: Any) -> ActionResult:
    try:
        pg = _require_pyautogui()
    except ImportError:
        return ActionResult("Mouse control requires 'pyautogui'.")
    pg.scroll(450 if target == "up" else -450)
    return ActionResult(f"Scrolled {target}.")


@register_command(
    name="mouse_click",
    category="Input",
    description="Click, double-click, or right-click at the cursor.",
    triggers=["click", "double click", "right click"],
)
def handle_mouse_click(target: str, **_kwargs: Any) -> ActionResult:
    try:
        pg = _require_pyautogui()
    except ImportError:
        return ActionResult("Mouse control requires 'pyautogui'.")
    if target == "double":
        pg.doubleClick()
    elif target == "right":
        pg.rightClick()
    else:
        pg.click()
    return ActionResult(f"Performed {target} click.")
