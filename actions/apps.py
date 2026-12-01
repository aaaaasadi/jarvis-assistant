"""App launching, closing, and Windows window management actions."""

from __future__ import annotations

import os
import subprocess
import time
import winreg
from pathlib import Path
from typing import Any

from brain.fuzzy import best_fuzzy_match
from core.config import JarvisConfig
from core.registry import ActionResult, register_command

# Built-in Windows executables / URI commands
BUILTIN_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "command prompt": "cmd.exe",
    "cmd": "cmd.exe",
    "powershell": "powershell.exe",
    "task manager": "taskmgr.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "settings": "ms-settings:",
    "control panel": "control.exe",
    "snipping tool": "snippingtool.exe",
    "google chrome": "chrome.exe",
    "chrome": "chrome.exe",
    "microsoft edge": "msedge.exe",
    "edge": "msedge.exe",
    "visual studio code": "code",
    "vs code": "code",
    "vscode": "code",
    "spotify": "spotify.exe",
    "word": "winword.exe",
    "microsoft word": "winword.exe",
    "excel": "excel.exe",
    "microsoft excel": "excel.exe",
}


def discover_installed_apps() -> dict[str, str]:
    """Scan Start Menu shortcuts and Windows Registry App Paths for installed apps."""
    apps: dict[str, str] = dict(BUILTIN_APPS)

    start_dirs = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData"))
        / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("APPDATA", ""))
        / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    for folder in start_dirs:
        try:
            if not folder.is_dir():
                continue
            for lnk in folder.rglob("*.lnk"):
                stem = lnk.stem.lower().strip()
                if stem and "uninstall" not in stem and stem not in apps:
                    apps[stem] = str(lnk)
        except OSError:
            continue

    reg_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, reg_path) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    sub_name = winreg.EnumKey(key, i)
                    try:
                        with winreg.OpenKey(key, sub_name) as sub:
                            exe_path, _ = winreg.QueryValueEx(sub, "")
                            label = Path(sub_name).stem.lower()
                            if exe_path and label and label not in apps:
                                apps[label] = str(exe_path)
                    except OSError:
                        continue
        except OSError:
            continue

    return apps


def _resolve_app_target(target: str, config: JarvisConfig) -> tuple[str | None, str]:
    cleaned = target.strip().lower()
    if cleaned in config.app_aliases:
        cleaned = config.app_aliases[cleaned].lower()

    apps = discover_installed_apps()
    if cleaned in apps:
        return cleaned, apps[cleaned]

    match_name, _score = best_fuzzy_match(cleaned, apps.keys(), min_score=64.0)
    if match_name:
        return match_name, apps[match_name]
    return None, ""


@register_command(
    name="open_app",
    category="Apps",
    description="Open an installed Windows application by name or alias.",
    triggers=["open chrome", "launch vs code", "open notepad", "open calculator", "open task manager"],
)
def handle_open_app(target: str, config: JarvisConfig, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("Which app should I open?")

    # If the user asked for a website shortcut without a dot, delegate cleanly to web.
    t_low = target.strip().lower()
    if t_low in config.website_shortcuts:
        from actions.web import handle_open_website

        return handle_open_website(target=target, config=config)

    matched_name, launch_path = _resolve_app_target(target, config)
    if not matched_name:
        return ActionResult(f"I could not find an installed app matching '{target}'.")

    try:
        if launch_path.startswith("ms-settings:") or launch_path.endswith(".lnk"):
            os.startfile(launch_path)
        else:
            subprocess.Popen([launch_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return ActionResult(f"Opening {matched_name.title()}.")
    except OSError:
        try:
            os.startfile(launch_path)
            return ActionResult(f"Opening {matched_name.title()}.")
        except Exception as exc:
            return ActionResult(f"Could not launch {matched_name}: {exc}")


@register_command(
    name="close_app",
    category="Apps",
    description="Close a running application by process name.",
    triggers=["close notepad", "close chrome", "close spotify"],
)
def handle_close_app(target: str, config: JarvisConfig, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("Which app should I close?")
    try:
        import psutil
    except ImportError:
        return ActionResult("Closing apps requires the 'psutil' package. Run: pip install -r requirements.txt")

    cleaned = config.app_aliases.get(target.lower(), target.lower()).strip()
    proc_names: dict[str, list[Any]] = {}
    for proc in psutil.process_iter(["name"]):
        pname = (proc.info.get("name") or "").lower()
        if pname:
            proc_names.setdefault(pname.removesuffix(".exe"), []).append(proc)

    match_key, _ = best_fuzzy_match(cleaned, proc_names.keys(), min_score=65.0)
    if not match_key:
        return ActionResult(f"No running app matching '{target}' was found.")

    closed = 0
    for proc in proc_names[match_key]:
        try:
            proc.terminate()
            closed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return ActionResult(f"Closed {match_key} ({closed} process{'es' if closed != 1 else ''}).")


@register_command(
    name="close_all_apps",
    category="Apps",
    description="Close common user applications (requires confirmation).",
    triggers=["close all apps"],
    dangerous=True,
)
def handle_close_all_apps(**_kwargs: Any) -> ActionResult:
    try:
        import psutil
    except ImportError:
        return ActionResult("Requires 'psutil' package.")

    safe_skip = {"explorer", "python", "pythonw", "code", "cmd", "powershell", "windowsterminal"}
    closed = 0
    for proc in psutil.process_iter(["name", "username"]):
        pname = (proc.info.get("name") or "").lower().removesuffix(".exe")
        if not pname or pname in safe_skip:
            continue
        if pname in {"chrome", "msedge", "notepad", "calc", "calculatorapp", "spotify", "winword", "excel"}:
            try:
                proc.terminate()
                closed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    return ActionResult(f"Closed {closed} user application(s).")


@register_command(
    name="window_control",
    category="Apps",
    description="Minimize, maximize, snap left/right, switch window, or show desktop.",
    triggers=["minimize", "maximize", "show desktop", "snap left", "snap right", "switch window"],
)
def handle_window_control(target: str, **_kwargs: Any) -> ActionResult:
    try:
        import pyautogui
    except ImportError:
        return ActionResult("Window controls require 'pyautogui'. Run: pip install -r requirements.txt")

    actions = {
        "desktop": lambda: pyautogui.hotkey("win", "d"),
        "minimize": lambda: pyautogui.hotkey("win", "down"),
        "maximize": lambda: pyautogui.hotkey("win", "up"),
        "snap_left": lambda: pyautogui.hotkey("win", "left"),
        "snap_right": lambda: pyautogui.hotkey("win", "right"),
        "switch": lambda: pyautogui.hotkey("alt", "tab"),
    }
    fn = actions.get(target)
    if not fn:
        return ActionResult("Unknown window action.")
    fn()
    time.sleep(0.05)
    return ActionResult(f"Done: {target.replace('_', ' ')}.")
