"""Safe file and folder operations inside user directories."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from core.registry import ActionResult, register_command

USER_FOLDERS = {
    "downloads": Path.home() / "Downloads",
    "documents": Path.home() / "Documents",
    "desktop": Path.home() / "Desktop",
    "pictures": Path.home() / "Pictures",
}


def _safe_user_target(raw_name: str, default_dir: Path) -> Path:
    safe_name = Path(raw_name.strip()).name
    if not safe_name:
        raise ValueError("Empty file or folder name.")
    return default_dir / safe_name


@register_command(
    name="open_folder",
    category="Files",
    description="Open Downloads, Documents, Desktop, or Pictures in File Explorer.",
    triggers=["open downloads", "open documents", "open desktop", "open pictures"],
)
def handle_open_folder(target: str, **_kwargs: Any) -> ActionResult:
    folder = USER_FOLDERS.get(target.lower())
    if not folder or not folder.exists():
        return ActionResult(f"Folder '{target}' not found.")
    os.startfile(str(folder))
    return ActionResult(f"Opening {target.title()} folder.")


@register_command(
    name="find_file",
    category="Files",
    description="Find and open a matching file in Desktop, Documents, or Downloads.",
    triggers=["find file resume"],
)
def handle_find_file(target: str, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("Which file name should I search for?")
    needle = target.lower()
    for folder in (USER_FOLDERS["desktop"], USER_FOLDERS["documents"], USER_FOLDERS["downloads"]):
        if not folder.exists():
            continue
        for root, dirs, files in os.walk(folder):
            # Skip hidden/venv folders so searches stay fast.
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"node_modules", "__pycache__"}]
            for fname in files:
                if needle in fname.lower():
                    found = Path(root) / fname
                    os.startfile(str(found))
                    return ActionResult(f"Found and opened {fname}.")
    return ActionResult(f"Could not find a file matching '{target}' in your user folders.")


@register_command(
    name="create_folder",
    category="Files",
    description="Create a folder on your Desktop.",
    triggers=["create folder notes"],
)
def handle_create_folder(target: str, **_kwargs: Any) -> ActionResult:
    try:
        folder = _safe_user_target(target, USER_FOLDERS["desktop"])
        folder.mkdir(parents=True, exist_ok=True)
        return ActionResult(f"Created folder {folder.name} on Desktop.")
    except Exception as exc:
        return ActionResult(f"Could not create folder: {exc}")


@register_command(
    name="create_file",
    category="Files",
    description="Create a text file on your Desktop.",
    triggers=["create file ideas.txt"],
)
def handle_create_file(target: str, **_kwargs: Any) -> ActionResult:
    try:
        name = target.strip()
        if "." not in Path(name).name:
            name = f"{name}.txt"
        file_path = _safe_user_target(name, USER_FOLDERS["desktop"])
        file_path.touch(exist_ok=True)
        return ActionResult(f"Created {file_path.name} on Desktop.")
    except Exception as exc:
        return ActionResult(f"Could not create file: {exc}")


@register_command(
    name="delete_file",
    category="Files",
    description="Move a matching file on Desktop/Downloads to the Recycle Bin (confirmation required).",
    triggers=["delete file test.txt"],
    dangerous=True,
)
def handle_delete_file(target: str, **_kwargs: Any) -> ActionResult:
    safe_name = Path(target.strip()).name
    if not safe_name:
        return ActionResult("Specify a file name to delete.")

    for folder in (USER_FOLDERS["desktop"], USER_FOLDERS["downloads"], USER_FOLDERS["documents"]):
        candidate = folder / safe_name
        if candidate.is_file():
            # Move safely to Windows Recycle Bin using PowerShell FileIO.FileSystem (no permanent rm!).
            escaped = str(candidate).replace("'", "''")
            ps = (
                "Add-Type -AssemblyName Microsoft.VisualBasic; "
                f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('{escaped}', "
                "'OnlyErrorDialogs', 'SendToRecycleBin')"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, timeout=8)
            return ActionResult(f"Moved {safe_name} to the Recycle Bin.")
    return ActionResult(f"Could not find '{safe_name}' in Desktop, Downloads, or Documents.")
