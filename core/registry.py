"""Decorator-based command registry for Jarvis.

Adding a new voice command only requires registering a small handler function
with its action name, category, and example trigger phrases.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ActionResult:
    """Standard response returned by every command handler."""

    reply: str
    url: str | None = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class CommandSpec:
    """Metadata for a registered whitelisted Jarvis command."""

    name: str
    category: str
    description: str
    triggers: list[str]
    handler: Callable[..., ActionResult | str]
    dangerous: bool = False


class CommandRegistry:
    """Stores all allowed whitelisted commands by name."""

    def __init__(self) -> None:
        self._commands: dict[str, CommandSpec] = {}

    def register(
        self,
        name: str,
        category: str,
        description: str,
        triggers: list[str] | None = None,
        dangerous: bool = False,
    ) -> Callable[[Callable[..., ActionResult | str]], Callable[..., ActionResult | str]]:
        """Decorator that registers a function as an executable Jarvis command."""

        def decorator(func: Callable[..., ActionResult | str]) -> Callable[..., ActionResult | str]:
            self._commands[name] = CommandSpec(
                name=name,
                category=category,
                description=description,
                triggers=list(triggers or []),
                handler=func,
                dangerous=dangerous,
            )
            return func

        return decorator

    def get(self, name: str) -> CommandSpec | None:
        return self._commands.get(name)

    def all_commands(self) -> list[CommandSpec]:
        return list(self._commands.values())

    def allowed_names(self) -> set[str]:
        return set(self._commands.keys())

    def categories(self) -> list[str]:
        return sorted({spec.category for spec in self._commands.values()})


# Shared global registry populated by importing actions/*
registry = CommandRegistry()
register_command = registry.register
