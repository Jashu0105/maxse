"""Tests for ephemeral Playwright browser tools."""

from __future__ import annotations

import builtins
import sys

import pytest

from maxse.core.cancel import CancelToken
from maxse.platform.common.system import SystemActionError
from maxse.tools.browser import BrowserSession, PlaywrightDriver, browser_tools
from maxse.tools.registry import ToolRegistry


class _FakePage:
    def __init__(self) -> None:
        self.urls: list[str] = []
        self.clicks: list[str] = []
        self.typed: list[str] = []
        self.closed = False

    def open_url(self, url: str) -> str:
        self.urls.append(url)
        return "Example Page"

    def read_page(self) -> str:
        return "Visible body text"

    def click(self, text: str) -> str:
        self.clicks.append(text)
        return f"clicked {text}"

    def type_text(self, text: str) -> str:
        self.typed.append(text)
        return "typed text"

    def close(self) -> None:
        self.closed = True


def test_fake_browser_session_lifecycle_and_risk_levels() -> None:
    page = _FakePage()
    session = BrowserSession(factory=lambda: page)
    reg = ToolRegistry()
    for t in browser_tools(session):
        reg.register(t)

    open_t = reg.get("open_url")
    read_t = reg.get("read_page")
    click_t = reg.get("click_on_page")
    type_t = reg.get("type_on_page")
    assert open_t is not None and open_t.risk == "external"
    assert read_t is not None and read_t.risk == "read"
    assert click_t is not None and click_t.risk == "external"
    assert type_t is not None and type_t.risk == "external"

    assert reg.run(open_t, {"url": "file:///etc/hosts"}, CancelToken()).startswith("denied:")
    assert reg.run(open_t, {"url": "https://example.com"}, CancelToken()) == "opened Example Page"
    assert reg.run(read_t, {}, CancelToken()) == "Visible body text"
    assert reg.run(click_t, {"text": "Submit"}, CancelToken()) == "clicked Submit"
    assert reg.run(type_t, {"text": "hello"}, CancelToken()) == "typed text"

    session.close()
    assert page.closed is True


def test_missing_playwright_gives_install_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "playwright.sync_api", raising=False)
    real_import = builtins.__import__

    def fake_import(
        name: str,
        globals: dict[str, object] | None = None,
        locals: dict[str, object] | None = None,
        fromlist: tuple[str, ...] = (),
        level: int = 0,
    ) -> object:
        if name.startswith("playwright"):
            raise ImportError("no playwright")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(SystemActionError, match="maxse\\[browser\\]"):
        PlaywrightDriver()
