"""Ephemeral Chromium browser tools via Playwright."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import urlparse

from maxse.core.cancel import CancelToken
from maxse.platform.common.system import SystemActionError
from maxse.safety.policy import ToolDenied
from maxse.tools.registry import Tool
from maxse.tools.system import as_handler

MAX_PAGE_CHARS = 20_000
NAV_TIMEOUT_MS = 30_000
CLICK_TIMEOUT_MS = 10_000


class BrowserDriver(Protocol):
    """Minimal browser page operations for a single task."""

    def open_url(self, url: str) -> str: ...

    def read_page(self) -> str: ...

    def click(self, text: str) -> str: ...

    def type_text(self, text: str) -> str: ...

    def close(self) -> None: ...


class PlaywrightDriver:
    """Headed Chromium driver using a fresh ephemeral context per session."""

    def __init__(self) -> None:
        try:
            sync_api = importlib.import_module("playwright.sync_api")
        except ImportError as exc:
            raise SystemActionError(
                "the browser needs Playwright. Install it with: pip install 'maxse[browser]', "
                "then run: python -m playwright install chromium"
            ) from exc

        self._pw = sync_api.sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=False)
        self._context = self._browser.new_context()
        self._page = self._context.new_page()
        self._page.set_default_navigation_timeout(NAV_TIMEOUT_MS)
        self._page.set_default_timeout(CLICK_TIMEOUT_MS)

    def open_url(self, url: str) -> str:
        self._page.goto(url, timeout=NAV_TIMEOUT_MS)
        title = str(self._page.title() or "").strip()
        return title or url

    def read_page(self) -> str:
        text = str(self._page.inner_text("body") or "")
        return text[:MAX_PAGE_CHARS]

    def click(self, text: str) -> str:
        self._page.get_by_text(text).first.click(timeout=CLICK_TIMEOUT_MS)
        return f"clicked {text}"

    def type_text(self, text: str) -> str:
        self._page.keyboard.type(text)
        return "typed text"

    def close(self) -> None:
        try:
            self._context.close()
        finally:
            try:
                self._browser.close()
            finally:
                self._pw.stop()


class BrowserSession:
    """Lazily creates one BrowserDriver per task and closes it afterwards."""

    def __init__(
        self,
        factory: Callable[[], BrowserDriver] | None = None,
        driver: BrowserDriver | None = None,
    ) -> None:
        default_factory: Callable[[], BrowserDriver] = PlaywrightDriver
        self._factory: Callable[[], BrowserDriver] = default_factory if factory is None else factory
        self._driver = driver

    def page(self) -> BrowserDriver:
        if self._driver is None:
            self._driver = self._factory()
        return self._driver

    def close(self) -> None:
        if self._driver is not None:
            try:
                self._driver.close()
            finally:
                self._driver = None


def _check_http_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ToolDenied("only http and https web addresses can be used")
    return cleaned


def browser_tools(session: BrowserSession) -> list[Tool]:
    """Create open_url, read_page, click_on_page, and type_on_page tools."""

    def open_url(args: dict[str, Any], _cancel: CancelToken) -> str:
        url = _check_http_url(str(args["url"]))
        title = session.page().open_url(url)
        return f"opened {title}"

    def read_page(_args: dict[str, Any], _cancel: CancelToken) -> str:
        return session.page().read_page()[:MAX_PAGE_CHARS]

    def click_on_page(args: dict[str, Any], _cancel: CancelToken) -> str:
        return session.page().click(str(args["text"]))

    def type_on_page(args: dict[str, Any], _cancel: CancelToken) -> str:
        return session.page().type_text(str(args["text"]))

    return [
        Tool(
            name="open_url",
            description="Open an http/https URL in an ephemeral Chromium window.",
            parameters={
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
                "additionalProperties": False,
            },
            risk="external",
            handler=as_handler(open_url),
        ),
        Tool(
            name="read_page",
            description="Read visible text from the current browser page.",
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            risk="read",
            handler=as_handler(read_page),
        ),
        Tool(
            name="click_on_page",
            description="Click an element matching visible text on the current page.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
            risk="external",
            handler=as_handler(click_on_page),
        ),
        Tool(
            name="type_on_page",
            description="Type text into the focused element on the current browser page.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
            risk="external",
            handler=as_handler(type_on_page),
        ),
    ]
