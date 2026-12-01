"""Action modules package; importing register_all_actions loads every command."""

from __future__ import annotations


def register_all_actions() -> None:
    """Import every action module so @register_command decorators execute."""
    from actions import apps, files, info, input as input_actions, productivity, system, web  # noqa: F401
