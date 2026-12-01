"""Logging setup for Jarvis.

Logs text events (heard phrases, matched intents, confidence, results, errors)
to both console and a rotating file in data/. Raw audio is never stored.
"""

from __future__ import annotations

import io
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logger(log_file: Path, level: int = logging.INFO) -> logging.Logger:
    """Create and configure the shared 'jarvis' logger."""
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("jarvis")
    logger.setLevel(level)
    logger.propagate = False

    # Avoid adding duplicate handlers if setup_logger is called more than once.
    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)

    # Reconfigure stdout to UTF-8 when available so Windows cp1252 terminals do not fail.
    if isinstance(sys.stdout, io.TextIOWrapper):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except OSError:
            pass

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def log_interaction(
    logger: logging.Logger,
    heard: str,
    intent: str,
    confidence: float,
    result: str,
    engine: str = "offline",
) -> None:
    """Record a structured interaction entry without storing any audio."""
    logger.info(
        'HEARD="%s" | ENGINE=%s | CONF=%.2f | INTENT=%s | RESULT="%s"',
        heard,
        engine,
        confidence,
        intent,
        result,
    )
