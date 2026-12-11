"""Shared test helpers, fake tools, gates, and sinks."""

from __future__ import annotations

from typing import Any

from maxse.core.cancel import CancelToken
from maxse.safety.approval import Action
from maxse.tools.registry import Tool


class AllowAllGate:
    """Test gate that approves every action and records requests."""

    def __init__(self) -> None:
        self.actions: list[Action] = []

    def approve(self, action: Action) -> bool:
        self.actions.append(action)
        return True


class DenyAllGate:
    """Test gate that denies every action and records requests."""

    def __init__(self) -> None:
        self.actions: list[Action] = []

    def approve(self, action: Action) -> bool:
        self.actions.append(action)
        return False


class RecordingSink:
    """Records streamed text deltas and step events."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.steps: list[str] = []

    def on_text(self, text: str) -> None:
        self.texts.append(text)

    def on_step(self, message: str) -> None:
        self.steps.append(message)


def make_echo_tool() -> Tool:
    def _echo(args: dict[str, Any], _cancel: CancelToken) -> str:
        return f"echo: {args['text']}"

    return Tool(
        name="echo",
        description="Echo text back.",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        risk="read",
        handler=_echo,
    )


def make_write_tool(log: list[str] | None = None) -> Tool:
    def _write(args: dict[str, Any], _cancel: CancelToken) -> str:
        text = str(args["text"])
        if log is not None:
            log.append(text)
        return f"wrote: {text}"

    return Tool(
        name="write_note",
        description="Write a note in memory.",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        risk="write",
        handler=_write,
    )


def make_delete_tool(log: list[str] | None = None) -> Tool:
    def _delete(args: dict[str, Any], _cancel: CancelToken) -> str:
        target = str(args["target"])
        if log is not None:
            log.append(target)
        return f"deleted: {target}"

    return Tool(
        name="remove_note",
        description="Delete a note.",
        parameters={
            "type": "object",
            "properties": {"target": {"type": "string"}},
            "required": ["target"],
            "additionalProperties": False,
        },
        risk="destructive",
        handler=_delete,
    )
