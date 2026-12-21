"""Opt-in desktop mouse and keyboard control."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

from maxse.core.cancel import CancelToken
from maxse.platform.common.system import SystemActionError
from maxse.safety.policy import ToolDenied
from maxse.tools.registry import Tool, ToolRegistry
from maxse.tools.system import as_handler

DISABLED_MESSAGE = (
    "desktop control is off. Turn it on for this session with /desktop on, "
    "or start Maxse with MAXSE_DESKTOP_CONTROL=1."
)


@dataclass
class DesktopControl:
    """Session toggle and lazy driver holder for desktop UI automation."""

    enabled: bool = False
    driver: Any = None

    def get_driver(self) -> Any:
        if not self.enabled:
            raise ToolDenied(DISABLED_MESSAGE)
        if self.driver is not None:
            return self.driver
        try:
            self.driver = importlib.import_module("pyautogui")
        except ImportError as exc:
            raise SystemActionError(
                "desktop control needs pyautogui. Install it with: pip install 'maxse[desktop]'"
            ) from exc
        return self.driver


def desktop_tools(control: DesktopControl) -> list[Tool]:
    """Create opt-in desktop click and typing tools."""

    def click(args: dict[str, Any], _cancel: CancelToken) -> str:
        driver = control.get_driver()
        x = int(args["x"])
        y = int(args["y"])
        driver.click(x, y)
        return f"clicked ({x}, {y})"

    def type_text(args: dict[str, Any], _cancel: CancelToken) -> str:
        driver = control.get_driver()
        text = str(args["text"])
        driver.write(text, interval=0.02)
        return "typed text"

    return [
        Tool(
            name="click",
            description="Click the mouse at screen coordinates (x, y).",
            parameters={
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                },
                "required": ["x", "y"],
                "additionalProperties": False,
            },
            risk="system",
            handler=as_handler(click),
        ),
        Tool(
            name="type_text",
            description="Type text with the keyboard into the focused window.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
            risk="system",
            handler=as_handler(type_text),
        ),
    ]


def sync_desktop_tools(registry: ToolRegistry, desktop: DesktopControl) -> None:
    """Register or unregister desktop tools to match desktop.enabled."""
    tools = desktop_tools(desktop)
    if desktop.enabled:
        for tool in tools:
            if registry.get(tool.name) is None:
                registry.register(tool)
    else:
        for tool in tools:
            if registry.get(tool.name) is not None:
                registry.unregister(tool.name)
