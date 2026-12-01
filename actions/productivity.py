"""Productivity actions: SQLite notes/to-dos/reminders, timers, focus mode, clipboard."""

from __future__ import annotations

import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from core.config import JarvisConfig
from core.registry import ActionResult, register_command


def _db_path(config: JarvisConfig) -> Path:
    path = config.resolve_path("data/jarvis_data.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _init_db(db_file: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS todos (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, done INTEGER DEFAULT 0)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due_epoch REAL NOT NULL)"
    )
    conn.commit()
    return conn


def _schedule_alert(seconds: int, label: str, speaker: Any = None) -> None:
    def _worker() -> None:
        time.sleep(seconds)
        try:
            import winsound

            winsound.Beep(1046, 300)
        except Exception:
            pass
        if speaker is not None:
            speaker.speak(label, async_mode=True)

    threading.Thread(target=_worker, daemon=True).start()


@register_command(
    name="set_timer",
    category="Productivity",
    description="Set a countdown timer.",
    triggers=["set timer 5 minutes"],
)
def handle_set_timer(params: dict[str, Any], speaker: Any = None, **_kwargs: Any) -> ActionResult:
    secs = int(params.get("seconds", 60))
    _schedule_alert(secs, "Timer finished.", speaker=speaker)
    return ActionResult(f"Timer set for {secs} seconds.")


@register_command(
    name="focus_mode",
    category="Productivity",
    description="Start a Pomodoro focus timer (default 25 minutes).",
    triggers=["start focus 25 minutes"],
)
def handle_focus_mode(params: dict[str, Any], speaker: Any = None, **_kwargs: Any) -> ActionResult:
    secs = int(params.get("seconds", 25 * 60))
    mins = max(1, round(secs / 60))
    _schedule_alert(secs, "Focus session complete. Time for a break.", speaker=speaker)
    return ActionResult(f"Focus session started for {mins} minutes.")


@register_command(
    name="set_reminder",
    category="Productivity",
    description="Set a persisted reminder with spoken alert.",
    triggers=["remind me in 10 minutes to drink water"],
)
def handle_set_reminder(
    target: str,
    params: dict[str, Any],
    config: JarvisConfig,
    speaker: Any = None,
    **_kwargs: Any,
) -> ActionResult:
    secs = int(params.get("seconds", 60))
    msg = target or "Check your reminder"
    with _init_db(_db_path(config)) as conn:
        conn.execute("INSERT INTO reminders (text, due_epoch) VALUES (?, ?)", (msg, time.time() + secs))
    _schedule_alert(secs, f"Reminder: {msg}", speaker=speaker)
    return ActionResult(f"Reminder set: {msg}.")


@register_command(
    name="add_note",
    category="Productivity",
    description="Save a timestamped note in SQLite.",
    triggers=["take a note buy milk"],
)
def handle_add_note(target: str, config: JarvisConfig, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("What should I write in the note?")
    with _init_db(_db_path(config)) as conn:
        conn.execute(
            "INSERT INTO notes (text, created_at) VALUES (?, datetime('now', 'localtime'))",
            (target.strip(),),
        )
    return ActionResult(f"Note saved: {target.strip()}.")


@register_command(
    name="read_notes",
    category="Productivity",
    description="Read recent saved notes.",
    triggers=["read my notes"],
)
def handle_read_notes(config: JarvisConfig, **_kwargs: Any) -> ActionResult:
    with _init_db(_db_path(config)) as conn:
        rows = conn.execute("SELECT text FROM notes ORDER BY id DESC LIMIT 5").fetchall()
    if not rows:
        return ActionResult("You have no saved notes.")
    joined = "; ".join(r[0] for r in rows)
    return ActionResult(f"Recent notes: {joined}.")


@register_command(
    name="add_todo",
    category="Productivity",
    description="Add an item to your to-do list.",
    triggers=["add todo study python"],
)
def handle_add_todo(target: str, config: JarvisConfig, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("What task should I add?")
    with _init_db(_db_path(config)) as conn:
        conn.execute("INSERT INTO todos (text) VALUES (?)", (target.strip(),))
    return ActionResult(f"Added to-do: {target.strip()}.")


@register_command(
    name="list_todos",
    category="Productivity",
    description="Read items from your to-do list.",
    triggers=["list todos"],
)
def handle_list_todos(config: JarvisConfig, **_kwargs: Any) -> ActionResult:
    with _init_db(_db_path(config)) as conn:
        rows = conn.execute("SELECT id, text FROM todos WHERE done = 0 ORDER BY id ASC").fetchall()
    if not rows:
        return ActionResult("Your to-do list is empty.")
    items = "; ".join(f"{idx + 1}. {r[1]}" for idx, r in enumerate(rows[:6]))
    return ActionResult(f"To-dos: {items}.")


@register_command(
    name="remove_todo",
    category="Productivity",
    description="Remove a to-do item by number or text.",
    triggers=["remove todo 1"],
)
def handle_remove_todo(target: str, config: JarvisConfig, **_kwargs: Any) -> ActionResult:
    with _init_db(_db_path(config)) as conn:
        rows = conn.execute("SELECT id, text FROM todos WHERE done = 0 ORDER BY id ASC").fetchall()
        if not rows:
            return ActionResult("Your to-do list is already empty.")
        if target.isdigit():
            idx = int(target) - 1
            if 0 <= idx < len(rows):
                conn.execute("DELETE FROM todos WHERE id = ?", (rows[idx][0],))
                return ActionResult(f"Removed to-do: {rows[idx][1]}.")
        for row_id, text in rows:
            if target.lower() in text.lower():
                conn.execute("DELETE FROM todos WHERE id = ?", (row_id,))
                return ActionResult(f"Removed to-do: {text}.")
    return ActionResult(f"Could not find to-do '{target}'.")


@register_command(
    name="read_clipboard",
    category="Productivity",
    description="Read the current text in your Windows clipboard.",
    triggers=["read clipboard", "what did i copy"],
)
def handle_read_clipboard(**_kwargs: Any) -> ActionResult:
    try:
        import pyperclip

        clip = pyperclip.paste().strip()
    except Exception:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        clip = res.stdout.strip()
    if not clip:
        return ActionResult("Your clipboard is empty.")
    preview = clip[:180] + ("..." if len(clip) > 180 else "")
    return ActionResult(f"Clipboard says: {preview}")
