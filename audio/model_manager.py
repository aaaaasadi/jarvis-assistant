"""Download and load the offline Vosk speech model.

Uses only Python's standard library for downloading and extracting the free
Vosk small English model (~40 MB) once, so all future runs work 100% offline.
"""

from __future__ import annotations

import logging
import shutil
import urllib.request
import zipfile
from pathlib import Path
from typing import Any


def is_valid_vosk_model(model_path: Path) -> bool:
    """Return True if model_path looks like an extracted Vosk model directory."""
    if not model_path.is_dir():
        return False
    # Standard Vosk models contain 'am' and 'conf' folders (or 'final.mdl').
    return (model_path / "conf").is_dir() or (model_path / "am").is_dir()


def _safe_extract_zip(zip_path: Path, destination: Path) -> None:
    """Extract zip_path into destination while blocking path-traversal entries."""
    dest_resolved = destination.resolve()
    with zipfile.ZipFile(zip_path, "r") as archive:
        for member in archive.infolist():
            target = (dest_resolved / member.filename).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f"Unsafe zip entry blocked: {member.filename}")
        archive.extractall(dest_resolved)


def _download_with_progress(url: str, dest_path: Path, timeout: int = 30) -> None:
    """Stream-download a file with timeout so stalled networks do not hang forever."""
    req = urllib.request.Request(url, headers={"User-Agent": "JarvisAssistant/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as response, dest_path.open("wb") as out:
        total_size = int(response.headers.get("Content-Length") or 0)
        downloaded = 0
        while True:
            chunk = response.read(65536)
            if not chunk:
                break
            out.write(chunk)
            downloaded += len(chunk)
            if total_size > 0:
                percent = min(100, int(downloaded * 100 / total_size))
                print(f"\rDownloading Vosk model: {percent:3d}%", end="", flush=True)
    if total_size > 0:
        print()


def ensure_vosk_model(
    model_path: Path,
    model_url: str,
    logger: logging.Logger | None = None,
) -> Path:
    """Ensure the offline Vosk model exists locally, downloading it once if needed."""
    if is_valid_vosk_model(model_path):
        return model_path

    models_dir = model_path.parent
    models_dir.mkdir(parents=True, exist_ok=True)
    zip_path = models_dir / f"{model_path.name}.zip"

    msg = f"Offline Vosk model not found at {model_path}. Downloading (~40 MB)..."
    if logger:
        logger.info(msg)
    else:
        print(msg)

    try:
        _download_with_progress(model_url, zip_path)
        _safe_extract_zip(zip_path, models_dir)
    except Exception as exc:
        raise RuntimeError(
            f"Could not download Vosk model automatically: {exc}\n"
            f"Manual fix: download {model_url} and extract it to {model_path}"
        ) from exc
    finally:
        if zip_path.exists():
            zip_path.unlink()

    if not is_valid_vosk_model(model_path):
        # Handle archives whose top-level folder name differs from config.
        extracted_dirs = [d for d in models_dir.iterdir() if is_valid_vosk_model(d)]
        if extracted_dirs:
            shutil.move(str(extracted_dirs[0]), str(model_path))

    if not is_valid_vosk_model(model_path):
        raise RuntimeError(f"Model extraction finished, but {model_path} is invalid.")

    if logger:
        logger.info("Vosk model ready at %s", model_path)
    return model_path


def load_vosk_model(model_path: Path) -> Any:
    """Load the Vosk model once into memory (shared by wake word and STT)."""
    try:
        import vosk
    except ImportError as exc:
        raise ImportError(
            "The 'vosk' package is not installed. Run: pip install -r requirements.txt"
        ) from exc

    # Hide verbose Kaldi C++ startup logs so the console stays beginner-friendly.
    vosk.SetLogLevel(-1)
    return vosk.Model(str(model_path))
