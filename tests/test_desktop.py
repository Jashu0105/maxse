"""Tests for opt-in desktop control tools."""

from __future__ import annotations

import builtins
import sys
from collections.abc import Generator, Sequence

import pytest

from maxse.cli.main import _handle_chat_command, build_tools
from maxse.connectors.google import GoogleSession
from maxse.connectors.outlook import OutlookSession
from maxse.core.agent import NullSink, run_task
from maxse.core.cancel import CancelToken
from maxse.models.base import (
    Event,
    Message,
    Provider,
    TextDelta,
    ToolCall,
    ToolCallRequest,
    ToolSpec,
)
from maxse.safety.approval import Action
from maxse.tools.browser import BrowserSession
from maxse.tools.desktop import DISABLED_MESSAGE, DesktopControl, desktop_tools
from maxse.tools.registry import ToolRegistry
from maxse.voice import SpeechPlayer


class _FakeDriver:
    def __init__(self) -> None:
        self.clicks: list[tuple[int, int]] = []
        self.writes: list[tuple[str, float]] = []

    def click(self, x: int, y: int) -> None:
        self.clicks.append((x, y))

    def write(self, text: str, interval: float = 0.0) -> None:
        self.writes.append((text, interval))


class _CountingGate:
    def __init__(self, *, allow: bool = True) -> None:
        self.allow = allow
        self.actions: list[Action] = []

    def approve(self, action: Action) -> bool:
        self.actions.append(action)
        return self.allow


class _RecordingProvider(Provider):
    name = "mock"

    def __init__(self, turns: Sequence[Sequence[Event]]) -> None:
        self._turns = list(turns)
        self.seen_messages: list[list[Message]] = []
        self.seen_tools: list[list[str]] = []

    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Generator[Event, None, None]:
        self.seen_messages.append(list(messages))
        self.seen_tools.append([spec.name for spec in tools])
        turn = self._turns.pop(0) if self._turns else [TextDelta("done")]
        yield from turn


def _spec_names(registry: ToolRegistry) -> set[str]:
    return {spec.name for spec in registry.specs()}


def test_desktop_off_by_default_and_works_when_enabled() -> None:
    driver = _FakeDriver()
    control = DesktopControl(driver=driver)
    reg = ToolRegistry()
    for t in desktop_tools(control):
        reg.register(t)

    click_tool = reg.get("click")
    type_tool = reg.get("type_text")
    assert click_tool is not None and click_tool.risk == "system"
    assert type_tool is not None and type_tool.risk == "system"

    assert reg.run(click_tool, {"x": 10, "y": 20}, CancelToken()) == f"denied: {DISABLED_MESSAGE}"
    assert driver.clicks == []

    control.enabled = True
    assert reg.run(click_tool, {"x": 10, "y": 20}, CancelToken()) == "clicked (10, 20)"
    assert reg.run(type_tool, {"text": "hello"}, CancelToken()) == "typed text"
    assert driver.clicks == [(10, 20)]
    assert driver.writes == [("hello", 0.02)]


def test_missing_pyautogui_explains_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "pyautogui", raising=False)
    real_import = builtins.__import__

    def fake_import(
        name: str,
        globals: dict[str, object] | None = None,
        locals: dict[str, object] | None = None,
        fromlist: tuple[str, ...] = (),
        level: int = 0,
    ) -> object:
        if name == "pyautogui":
            raise ImportError("no pyautogui")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    control = DesktopControl(enabled=True)
    reg = ToolRegistry()
    for t in desktop_tools(control):
        reg.register(t)
    click_tool = reg.get("click")
    assert click_tool is not None
    out = reg.run(click_tool, {"x": 1, "y": 2}, CancelToken())
    assert "maxse[desktop]" in out


def test_build_tools_desktop_off_hides_tools_and_never_prompts_gate() -> None:
    driver = _FakeDriver()
    control = DesktopControl(enabled=False, driver=driver)
    reg, _guard = build_tools(
        [],
        control,
        BrowserSession(),
        GoogleSession(),
        OutlookSession(),
    )
    assert "click" not in _spec_names(reg)
    assert "type_text" not in _spec_names(reg)

    gate = _CountingGate(allow=True)
    provider = _RecordingProvider(
        [
            [
                ToolCallRequest(ToolCall(id="1", name="type_text", arguments={"text": "hello"})),
                ToolCallRequest(ToolCall(id="2", name="click", arguments={"x": 5, "y": 6})),
            ],
            [TextDelta("cannot control desktop")],
        ]
    )
    result = run_task(
        "type hello and click",
        history=[],
        provider=provider,
        registry=reg,
        gate=gate,
        sink=NullSink(),
        cancel=CancelToken(),
        step_limit=5,
    )
    assert result.stopped == "finished"
    assert "click" not in provider.seen_tools[0]
    assert "type_text" not in provider.seen_tools[0]
    assert gate.actions == []
    assert driver.clicks == []
    assert driver.writes == []
    tool_messages = [msg for msg in provider.seen_messages[1] if msg.role == "tool"]
    assert [msg.content for msg in tool_messages] == [
        "error: there is no tool named 'type_text'",
        "error: there is no tool named 'click'",
    ]


def test_build_tools_desktop_on_lists_tools_and_reaches_fake_driver() -> None:
    driver = _FakeDriver()
    control = DesktopControl(enabled=True, driver=driver)
    reg, _guard = build_tools(
        [],
        control,
        BrowserSession(),
        GoogleSession(),
        OutlookSession(),
    )
    assert {"click", "type_text"}.issubset(_spec_names(reg))

    gate = _CountingGate(allow=True)
    provider = _RecordingProvider(
        [
            [
                ToolCallRequest(ToolCall(id="1", name="click", arguments={"x": 12, "y": 34})),
                ToolCallRequest(ToolCall(id="2", name="type_text", arguments={"text": "hello"})),
            ],
            [TextDelta("done")],
        ]
    )
    result = run_task(
        "click and type",
        history=[],
        provider=provider,
        registry=reg,
        gate=gate,
        sink=NullSink(),
        cancel=CancelToken(),
        step_limit=5,
    )
    assert result.stopped == "finished"
    assert [action.tool for action in gate.actions] == ["click", "type_text"]
    assert driver.clicks == [(12, 34)]
    assert driver.writes == [("hello", 0.02)]


def test_chat_desktop_commands_toggle_registry_listing() -> None:
    driver = _FakeDriver()
    control = DesktopControl(enabled=False, driver=driver)
    google = GoogleSession()
    outlook = OutlookSession()
    reg, guard = build_tools([], control, BrowserSession(), google, outlook)
    speaker = SpeechPlayer()

    assert "click" not in _spec_names(reg)
    assert "type_text" not in _spec_names(reg)

    _handle_chat_command(
        "/desktop on",
        registry=reg,
        guard=guard,
        desktop=control,
        google=google,
        outlook=outlook,
        speaker=speaker,
        speak_enabled=False,
        transcriber_holder=[],
    )
    assert control.enabled is True
    assert {"click", "type_text"}.issubset(_spec_names(reg))

    # Toggling on again is idempotent.
    _handle_chat_command(
        "/desktop on",
        registry=reg,
        guard=guard,
        desktop=control,
        google=google,
        outlook=outlook,
        speaker=speaker,
        speak_enabled=False,
        transcriber_holder=[],
    )
    assert {"click", "type_text"}.issubset(_spec_names(reg))

    _handle_chat_command(
        "/desktop off",
        registry=reg,
        guard=guard,
        desktop=control,
        google=google,
        outlook=outlook,
        speaker=speaker,
        speak_enabled=False,
        transcriber_holder=[],
    )
    assert control.enabled is False
    assert "click" not in _spec_names(reg)
    assert "type_text" not in _spec_names(reg)

    # Toggling off again is idempotent.
    _handle_chat_command(
        "/desktop off",
        registry=reg,
        guard=guard,
        desktop=control,
        google=google,
        outlook=outlook,
        speaker=speaker,
        speak_enabled=False,
        transcriber_holder=[],
    )
    assert "click" not in _spec_names(reg)
    assert "type_text" not in _spec_names(reg)
