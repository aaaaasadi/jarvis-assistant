"""Windows system controls: volume, brightness, battery, stats, screenshots, power."""

from __future__ import annotations

import ctypes
import os
import socket
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from core.registry import ActionResult, register_command

# Windows Virtual-Key / WM_APPCOMMAND constants for fallback media volume control
_WM_APPCOMMAND = 0x0319
_APPCOMMAND_VOLUME_MUTE = 0x80000
_APPCOMMAND_VOLUME_DOWN = 0x90000
_APPCOMMAND_VOLUME_UP = 0xA0000


def _get_pycaw_endpoint() -> Any:
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    devices = AudioUtilities.GetSpeakers()
    interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def _send_volume_appcommand(cmd: int) -> None:
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    ctypes.windll.user32.SendMessageW(hwnd, _WM_APPCOMMAND, 0, cmd)


@register_command(
    name="volume_set",
    category="System",
    description="Set Windows master volume to 0-100 percent.",
    triggers=["volume 60", "set volume to 50"],
)
def handle_volume_set(params: dict[str, Any], **_kwargs: Any) -> ActionResult:
    level = max(0, min(100, int(params.get("level", 50))))
    try:
        endpoint = _get_pycaw_endpoint()
        endpoint.SetMasterVolumeLevelScalar(level / 100.0, None)
        return ActionResult(f"Volume {level} percent.")
    except Exception:
        return ActionResult("Exact volume percentage requires 'pycaw'. Try 'volume up' or install requirements.")


@register_command(
    name="volume_step",
    category="System",
    description="Turn Windows volume up or down.",
    triggers=["volume up", "volume down"],
)
def handle_volume_step(target: str, **_kwargs: Any) -> ActionResult:
    delta = 0.1 if target == "up" else -0.1
    try:
        endpoint = _get_pycaw_endpoint()
        current = float(endpoint.GetMasterVolumeLevelScalar())
        new_val = max(0.0, min(1.0, current + delta))
        endpoint.SetMasterVolumeLevelScalar(new_val, None)
        return ActionResult(f"Volume {round(new_val * 100)} percent.")
    except Exception:
        cmd = _APPCOMMAND_VOLUME_UP if target == "up" else _APPCOMMAND_VOLUME_DOWN
        for _ in range(3):
            _send_volume_appcommand(cmd)
        return ActionResult("Volume increased." if target == "up" else "Volume decreased.")


@register_command(
    name="volume_mute",
    category="System",
    description="Mute or unmute Windows speaker volume.",
    triggers=["mute volume", "unmute volume"],
)
def handle_volume_mute(target: str, **_kwargs: Any) -> ActionResult:
    mute_flag = 1 if target == "mute" else 0
    try:
        endpoint = _get_pycaw_endpoint()
        endpoint.SetMute(mute_flag, None)
        return ActionResult("Audio muted." if mute_flag else "Audio unmuted.")
    except Exception:
        _send_volume_appcommand(_APPCOMMAND_VOLUME_MUTE)
        return ActionResult("Toggled audio mute.")


def _set_wmi_brightness(level: int) -> bool:
    script = (
        "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
        f".WmiSetBrightness(1, {level})"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        timeout=5,
    )
    return res.returncode == 0


def _get_wmi_brightness() -> int | None:
    script = "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness"
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        timeout=5,
    )
    out = res.stdout.strip()
    return int(out) if out.isdigit() else None


@register_command(
    name="brightness_set",
    category="System",
    description="Set screen brightness (0-100).",
    triggers=["brightness 70", "set brightness to 80"],
)
def handle_brightness_set(params: dict[str, Any], **_kwargs: Any) -> ActionResult:
    level = max(0, min(100, int(params.get("level", 60))))
    if _set_wmi_brightness(level):
        return ActionResult(f"Brightness set to {level} percent.")
    return ActionResult("Brightness control is not supported on this display.")


@register_command(
    name="brightness_step",
    category="System",
    description="Increase or decrease screen brightness.",
    triggers=["brightness up", "brightness down"],
)
def handle_brightness_step(target: str, **_kwargs: Any) -> ActionResult:
    cur = _get_wmi_brightness()
    if cur is None:
        return ActionResult("Brightness control is not supported on this display.")
    nxt = max(0, min(100, cur + (15 if target == "up" else -15)))
    if _set_wmi_brightness(nxt):
        return ActionResult(f"Brightness {nxt} percent.")
    return ActionResult("Could not change brightness.")


@register_command(
    name="battery_status",
    category="System",
    description="Report laptop battery percentage and charging state.",
    triggers=["battery status", "am i charging"],
)
def handle_battery_status(**_kwargs: Any) -> ActionResult:
    try:
        import psutil
    except ImportError:
        return ActionResult("Battery status requires 'psutil'. Run: pip install -r requirements.txt")

    bat = psutil.sensors_battery()
    if not bat:
        return ActionResult("No battery detected on this device.")
    state = "plugged in and charging" if bat.power_plugged else "on battery"
    return ActionResult(f"Battery is at {round(bat.percent)} percent, {state}.")


@register_command(
    name="system_stats",
    category="System",
    description="Report CPU, RAM, and disk usage.",
    triggers=["tell me about my system", "system stats", "cpu usage"],
)
def handle_system_stats(**_kwargs: Any) -> ActionResult:
    try:
        import psutil
    except ImportError:
        return ActionResult("System stats require 'psutil'. Run: pip install -r requirements.txt")

    cpu = psutil.cpu_percent(interval=0.2)
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
    return ActionResult(
        f"CPU is at {cpu:.0f} percent, RAM {ram.percent:.0f} percent used, and C drive {disk.percent:.0f} percent full."
    )


@register_command(
    name="network_info",
    category="System",
    description="Report local IP address or connected Wi-Fi name.",
    triggers=["what is my ip address", "wifi name"],
)
def handle_network_info(target: str, **_kwargs: Any) -> ActionResult:
    if target == "wifi":
        res = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        for line in res.stdout.splitlines():
            if "SSID" in line and "BSSID" not in line:
                ssid = line.split(":", 1)[1].strip()
                if ssid:
                    return ActionResult(f"Connected to Wi-Fi network {ssid}.")
        return ActionResult("Not connected to Wi-Fi.")

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
    except OSError:
        ip = socket.gethostbyname(socket.gethostname())
    return ActionResult(f"Your local IP address is {ip}.")


@register_command(
    name="wifi_toggle",
    category="System",
    description="Enable/disable Wi-Fi (opens Settings if Admin rights are needed).",
    triggers=["turn wifi off", "turn wifi on"],
)
def handle_wifi_toggle(target: str, **_kwargs: Any) -> ActionResult:
    state = "enabled" if target == "on" else "disabled"
    res = subprocess.run(
        ["netsh", "interface", "set", "interface", "Wi-Fi", f"admin={state}"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if res.returncode == 0:
        return ActionResult(f"Wi-Fi {state}.")
    os.startfile("ms-settings:network-wifi")
    return ActionResult("Windows requires administrator permission to toggle Wi-Fi directly; opened Wi-Fi Settings.")


@register_command(
    name="open_settings",
    category="System",
    description="Open specific Windows Settings pages (Bluetooth, Airplane mode, Night light).",
    triggers=["open bluetooth", "airplane mode", "night light"],
)
def handle_open_settings(target: str, **_kwargs: Any) -> ActionResult:
    pages = {
        "bluetooth": (
            "ms-settings:bluetooth",
            "Windows blocks unprivileged desktop apps from toggling Bluetooth directly; opened Bluetooth Settings.",
        ),
        "airplane": (
            "ms-settings:network-airplanemode",
            "Windows blocks apps from toggling Airplane mode directly; opened Airplane mode Settings.",
        ),
        "nightlight": (
            "ms-settings:nightlight",
            "Opened Windows Night light settings.",
        ),
    }
    uri, msg = pages.get(target, ("ms-settings:", "Opened Windows Settings."))
    os.startfile(uri)
    return ActionResult(msg)


@register_command(
    name="toggle_dark_mode",
    category="System",
    description="Toggle Windows app light/dark theme.",
    triggers=["toggle dark mode", "dark mode"],
)
def handle_toggle_dark_mode(**_kwargs: Any) -> ActionResult:
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_ALL_ACCESS) as key:
            cur, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            new_val = 0 if cur == 1 else 1
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, new_val)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, new_val)
        return ActionResult("Switched to Light mode." if new_val == 1 else "Switched to Dark mode.")
    except OSError as exc:
        return ActionResult(f"Could not toggle dark mode: {exc}")


@register_command(
    name="take_screenshot",
    category="System",
    description="Save a screenshot to Pictures/Screenshots.",
    triggers=["take a screenshot", "screenshot active window"],
)
def handle_take_screenshot(target: str, **_kwargs: Any) -> ActionResult:
    try:
        from PIL import ImageGrab
    except ImportError:
        return ActionResult("Screenshots require 'Pillow'. Run: pip install -r requirements.txt")

    shots_dir = Path.home() / "Pictures" / "Screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    out_file = shots_dir / f"jarvis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    img = ImageGrab.grab()
    img.save(out_file)
    return ActionResult(f"Screenshot saved to Pictures Screenshots ({out_file.name}).")


@register_command(
    name="empty_recycle_bin",
    category="System",
    description="Empty the Windows Recycle Bin (requires confirmation).",
    triggers=["empty recycle bin"],
    dangerous=True,
)
def handle_empty_recycle_bin(**_kwargs: Any) -> ActionResult:
    # SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND = 0x7
    ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x07)
    return ActionResult("Recycle Bin emptied.")


@register_command(
    name="power_action",
    category="System",
    description="Lock, sleep, hibernate, restart, shutdown, or sign out.",
    triggers=["lock screen", "sleep laptop", "restart", "shutdown", "sign out"],
    dangerous=True,
)
def handle_power_action(target: str, **_kwargs: Any) -> ActionResult:
    if target == "lock":
        ctypes.windll.user32.LockWorkStation()
        return ActionResult("Workstation locked.")
    if target == "sleep":
        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
        return ActionResult("Putting PC to sleep.")
    if target == "hibernate":
        subprocess.run(["shutdown", "/h"], check=False)
        return ActionResult("Hibernating PC.")
    if target == "restart":
        subprocess.run(["shutdown", "/r", "/t", "5"], check=False)
        return ActionResult("Restarting in 5 seconds.")
    if target == "shutdown":
        subprocess.run(["shutdown", "/s", "/t", "5"], check=False)
        return ActionResult("Shutting down in 5 seconds.")
    if target == "sign_out":
        subprocess.run(["shutdown", "/l"], check=False)
        return ActionResult("Signing out.")
    return ActionResult("Unknown power action.")
