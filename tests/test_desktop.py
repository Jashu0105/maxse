"""Tests for opt-in desktop control tools."""

from __future__ import annotations

import builtins
import sys

import pytest

from maxse.core.cancel import CancelToken
from maxse.tools.desktop import DISABLED_MESSAGE, DesktopControl, desktop_tools
from maxse.tools.registry import ToolRegistry


class _FakeDriver:
    def __init__(self) -> None:
        self.clicks: list[tuple[int, int]] = []
        self.writes: list[tuple[str, float]] = []

    def click(self, x: int, y: int) -> None:
        self.clicks.append((x, y))

    def write(self, text: str, interval: float = 0.0) -> None:
        self.writes.append((text, interval))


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
