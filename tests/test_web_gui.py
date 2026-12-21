"""Tests for the local WSGI web interface, security headers, approvals, and Stop."""

from __future__ import annotations

import threading
import time
from collections.abc import Generator, Sequence
from typing import Any

import httpx

from maxse.cli.main import build_tools
from maxse.connectors.google import GoogleSession
from maxse.connectors.outlook import OutlookSession
from maxse.core.settings import Settings
from maxse.models.base import (
    Event,
    Message,
    Provider,
    TextDelta,
    ToolCall,
    ToolCallRequest,
    ToolSpec,
)
from maxse.tools.browser import BrowserSession
from maxse.tools.desktop import DesktopControl
from maxse.tools.registry import ToolRegistry
from maxse.ui.web.server import CSP_HEADER, STATIC_DIR, WebApp, WebServer
from tests.fake_tools import make_write_tool


class _DynamicMockProvider(Provider):
    name = "mock"

    def __init__(self, fn: Any) -> None:
        self._fn = fn

    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Generator[Event, None, None]:
        yield from self._fn(messages, tools)


def _wait_for_event(
    client: httpx.Client,
    token: str,
    kind: str,
    *,
    since: int = 0,
    timeout: float = 5.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    cursor = since
    while time.monotonic() < deadline:
        resp = client.get(f"/api/events?since={cursor}", headers={"X-Maxse-Token": token})
        for ev in resp.json()["events"]:
            cursor = ev["index"] + 1
            if ev["kind"] == kind:
                return dict(ev)
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for event {kind!r}")


def test_web_security_headers_host_token_and_static_allowlist() -> None:
    app = WebApp(
        settings=Settings(),
        provider=_DynamicMockProvider(lambda _m, _t: [TextDelta("ok")]),
        registry=ToolRegistry(),
        desktop=DesktopControl(),
        google=GoogleSession(),
        token="secret-tok",
    )
    server = WebServer(app)
    server.start()
    try:
        with httpx.Client(base_url=server.base_url) as client:
            home = client.get("/")
            assert home.status_code == 200
            assert home.headers["content-security-policy"] == CSP_HEADER
            assert home.headers["cache-control"] == "no-store"

            assert client.get("/app.js").status_code == 200
            assert client.get("/app.css").status_code == 200
            assert client.get("/etc/passwd").status_code == 404

            tok_hdr = {"X-Maxse-Token": "secret-tok"}
            assert client.get("/api/status").status_code == 401
            assert client.get("/api/status", headers={"X-Maxse-Token": "wrong"}).status_code == 401
            assert client.get("/api/status", headers=tok_hdr).status_code == 200

            bad_host = client.get("/", headers={"Host": "evil.example"})
            assert bad_host.status_code == 403
    finally:
        server.close()

    # Static assets use no browser storage and load nothing remote.
    for fname in ("index.html", "app.js", "app.css"):
        text = (STATIC_DIR / fname).read_text(encoding="utf-8")
        forbidden_tokens = (
            "localStorage",
            "sessionStorage",
            "indexedDB",
            "document.cookie",
            "http://",
            "https://",
        )
        for forbidden in forbidden_tokens:
            assert forbidden not in text


def test_web_task_approval_deny_stop_conflict_desktop_cloud_and_clear() -> None:
    writes: list[str] = []
    reg = ToolRegistry()
    reg.register(make_write_tool(writes))

    turn_counter = {"n": 0}
    gate_unblock = threading.Event()

    def responder(messages: list[Message], _tools: list[ToolSpec]) -> list[Event]:
        last = messages[-1]
        if last.role == "user" and last.content == "write approved":
            return [ToolCallRequest(ToolCall(id="1", name="write_note", arguments={"text": "ok"}))]
        if last.role == "user" and last.content == "write denied":
            return [ToolCallRequest(ToolCall(id="2", name="write_note", arguments={"text": "no"}))]
        if last.role == "user" and last.content == "wait stop":
            call3 = ToolCall(id="3", name="write_note", arguments={"text": "stop"})
            return [ToolCallRequest(call3)]
        if last.role == "tool":
            return [TextDelta(f"Observed: {last.content}")]
        turn_counter["n"] += 1
        return [TextDelta("plain answer")]

    settings = Settings.from_env({"MAXSE_PROVIDER": "anthropic"})
    app = WebApp(
        settings=settings,
        provider=_DynamicMockProvider(responder),
        registry=reg,
        desktop=DesktopControl(),
        google=GoogleSession(),
        token="tok",
    )
    server = WebServer(app)
    server.start()
    headers = {"X-Maxse-Token": "tok"}
    try:
        with httpx.Client(base_url=server.base_url, headers=headers) as client:
            st = client.get("/api/status").json()
            assert st["cloud"] is True
            assert st["desktop"] is False

            assert client.post("/api/desktop", json={"enabled": True}).json()["desktop"] is True
            assert app.desktop.enabled is True

            # Plain text task.
            assert client.post("/api/task", json={"task": "hello"}).status_code == 202
            done = _wait_for_event(client, "tok", "done")
            assert done["stopped"] == "finished"

            # Approved write.
            since = done["index"] + 1
            assert client.post("/api/task", json={"task": "write approved"}).status_code == 202
            appr = _wait_for_event(client, "tok", "approval", since=since)
            assert client.post("/api/task", json={"task": "second"}).status_code == 409
            r_allow = client.post("/api/approval", json={"id": appr["id"], "allow": True})
            assert r_allow.status_code == 200
            done2 = _wait_for_event(client, "tok", "done", since=appr["index"] + 1)
            assert done2["stopped"] == "finished"
            assert writes == ["ok"]

            # Denied write.
            since = done2["index"] + 1
            assert client.post("/api/task", json={"task": "write denied"}).status_code == 202
            appr2 = _wait_for_event(client, "tok", "approval", since=since)
            r_deny = client.post("/api/approval", json={"id": appr2["id"], "allow": False})
            assert r_deny.status_code == 200
            done3 = _wait_for_event(client, "tok", "done", since=appr2["index"] + 1)
            assert done3["stopped"] == "finished"
            assert writes == ["ok"]

            # Stop while approval is waiting cancels task.
            since = done3["index"] + 1
            assert client.post("/api/task", json={"task": "wait stop"}).status_code == 202
            appr3 = _wait_for_event(client, "tok", "approval", since=since)
            assert client.post("/api/stop", json={}).status_code == 200
            done4 = _wait_for_event(client, "tok", "done", since=appr3["index"] + 1)
            assert done4["stopped"] == "cancelled"
            assert writes == ["ok"]

            # Clear emits cleared event.
            since = done4["index"] + 1
            assert client.post("/api/clear", json={}).status_code == 200
            cleared = _wait_for_event(client, "tok", "cleared", since=since)
            assert cleared["kind"] == "cleared"
            gate_unblock.set()
    finally:
        server.close()


def test_web_desktop_toggle_syncs_registry_listing() -> None:
    desktop = DesktopControl(enabled=False)
    reg, _guard = build_tools(
        [],
        desktop,
        BrowserSession(),
        GoogleSession(),
        OutlookSession(),
    )
    app = WebApp(
        settings=Settings(),
        provider=_DynamicMockProvider(lambda _m, _t: [TextDelta("ok")]),
        registry=reg,
        desktop=desktop,
        google=GoogleSession(),
        token="tok",
    )
    server = WebServer(app)
    server.start()
    headers = {"X-Maxse-Token": "tok"}
    try:
        with httpx.Client(base_url=server.base_url, headers=headers) as client:
            initial = {spec.name for spec in reg.specs()}
            assert "click" not in initial
            assert "type_text" not in initial

            r_on = client.post("/api/desktop", json={"enabled": True})
            assert r_on.status_code == 200
            assert r_on.json() == {"desktop": True}
            assert app.desktop.enabled is True
            enabled_names = {spec.name for spec in reg.specs()}
            assert {"click", "type_text"}.issubset(enabled_names)

            # Repeating the same state is idempotent.
            r_on_again = client.post("/api/desktop", json={"enabled": True})
            assert r_on_again.status_code == 200
            assert {"click", "type_text"}.issubset({spec.name for spec in reg.specs()})

            r_off = client.post("/api/desktop", json={"enabled": False})
            assert r_off.status_code == 200
            assert r_off.json() == {"desktop": False}
            assert app.desktop.enabled is False
            disabled_names = {spec.name for spec in reg.specs()}
            assert "click" not in disabled_names
            assert "type_text" not in disabled_names

            r_off_again = client.post("/api/desktop", json={"enabled": False})
            assert r_off_again.status_code == 200
            assert "click" not in {spec.name for spec in reg.specs()}
            assert "type_text" not in {spec.name for spec in reg.specs()}
    finally:
        server.close()
