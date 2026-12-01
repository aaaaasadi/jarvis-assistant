"""Optional Layer 2 intent parser using a local Ollama model (strict JSON only).

Disabled by default (config.llm_enabled = false). When enabled and Layer 1
confidence is low, asks a tiny local Ollama model to choose ONLY from the
whitelisted registered action names. Never runs raw shell commands.
"""

from __future__ import annotations

import json
import logging
import urllib.request
from typing import Any


def parse_with_ollama(
    text: str,
    allowed_actions: set[str],
    model: str = "qwen2.5:1.5b",
    endpoint: str = "http://localhost:11434/api/generate",
    logger: logging.Logger | None = None,
) -> dict[str, Any] | None:
    """Ask local Ollama for a strict JSON intent; validate against allowed_actions."""
    actions_list = ", ".join(sorted(allowed_actions))
    prompt = (
        "You are an intent classifier for a Windows assistant. "
        "Return ONLY valid JSON with keys: action, target, params. "
        f"Allowed actions: [{actions_list}]. "
        'If unsure, return {"action": "unknown", "target": "", "params": {}}. '
        f'User command: "{text}"'
    )

    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.0},
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=4) as response:
            body = json.loads(response.read().decode("utf-8"))
        raw_json = body.get("response", "").strip()
        parsed = json.loads(raw_json)
        if not isinstance(parsed, dict):
            return None
        action = str(parsed.get("action", "")).strip()
        if action not in allowed_actions:
            return None
        params = parsed.get("params", {})
        return {
            "action": action,
            "target": str(parsed.get("target", "")).strip(),
            "params": params if isinstance(params, dict) else {},
        }
    except Exception as exc:
        if logger:
            logger.debug("Optional Ollama LLM unavailable or skipped: %s", exc)
        return None
