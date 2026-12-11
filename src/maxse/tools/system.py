"""System tools: apps, volume, notifications, and clipboard."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from maxse.core.cancel import CancelToken
from maxse.platform.common.system import SystemActionError, SystemBackend, default_system
from maxse.tools.registry import Handler, Tool


def as_handler(fn: Callable[[dict[str, Any], CancelToken], str]) -> Handler:
    """Wrap a system tool function so SystemActionError becomes 'error: ...'."""

    def wrapper(args: dict[str, Any], cancel: CancelToken) -> str:
        try:
            return fn(args, cancel)
        except SystemActionError as exc:
            return f"error: {exc}"

    return wrapper


def system_tools(backend: SystemBackend | None = None) -> list[Tool]:
    """Create the OS system tools backed by backend."""
    sys_backend = default_system() if backend is None else backend

    def open_target(args: dict[str, Any], _cancel: CancelToken) -> str:
        target = str(args["target"])
        sys_backend.open_target(target)
        return f"opened {target.strip()}"

    def list_running_apps(_args: dict[str, Any], _cancel: CancelToken) -> str:
        apps = sys_backend.list_running_apps()
        return "\n".join(apps) if apps else "(no running apps)"

    def set_volume(args: dict[str, Any], _cancel: CancelToken) -> str:
        level = int(args["level"])
        sys_backend.set_volume(level)
        return f"volume set to {level}"

    def notify(args: dict[str, Any], _cancel: CancelToken) -> str:
        title = str(args["title"])
        message = str(args["message"])
        sys_backend.notify(title, message)
        return "notification shown"

    def read_clipboard(_args: dict[str, Any], _cancel: CancelToken) -> str:
        return sys_backend.read_clipboard()

    def write_clipboard(args: dict[str, Any], _cancel: CancelToken) -> str:
        sys_backend.write_clipboard(str(args["text"]))
        return "clipboard updated"

    return [
        Tool(
            name="open_target",
            description="Open an application name or http/https web address.",
            parameters={
                "type": "object",
                "properties": {"target": {"type": "string"}},
                "required": ["target"],
                "additionalProperties": False,
            },
            risk="system",
            handler=as_handler(open_target),
        ),
        Tool(
            name="list_running_apps",
            description="List currently running desktop applications.",
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            risk="read",
            handler=as_handler(list_running_apps),
        ),
        Tool(
            name="set_volume",
            description="Set the system output volume (0 to 100).",
            parameters={
                "type": "object",
                "properties": {
                    "level": {"type": "integer", "minimum": 0, "maximum": 100},
                },
                "required": ["level"],
                "additionalProperties": False,
            },
            risk="system",
            handler=as_handler(set_volume),
        ),
        Tool(
            name="notify",
            description="Show a desktop notification.",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "message": {"type": "string"},
                },
                "required": ["title", "message"],
                "additionalProperties": False,
            },
            risk="system",
            handler=as_handler(notify),
        ),
        Tool(
            name="read_clipboard",
            description="Read the current text from the system clipboard.",
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            risk="read",
            sensitive=True,
            handler=as_handler(read_clipboard),
        ),
        Tool(
            name="write_clipboard",
            description="Copy text to the system clipboard.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
            risk="write",
            sensitive=True,
            handler=as_handler(write_clipboard),
        ),
    ]
