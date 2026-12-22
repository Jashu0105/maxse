"""Tests for the local WSGI web interface, security headers, approvals, and Stop."""

from __future__ import annotations

import threading
import time
from collections.abc import Generator, Sequence
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from maxse.cli.main import build_tools
from maxse.connectors.google import GoogleSession
from maxse.connectors.outlook import OutlookSession
from maxse.core.cancel import CancelToken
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
from maxse.platform.common.detect import OSName
from maxse.tools.browser import BrowserSession
from maxse.tools.desktop import DesktopControl
from maxse.tools.registry import ToolRegistry
from maxse.ui.web.server import CSP_HEADER, STATIC_DIR, WebApp, WebServer
from maxse.voice import SPEAK_UNAVAILABLE_MESSAGE, SpeechPlayer, VoiceExtraMissing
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


class _FakeSpeaker(SpeechPlayer):
    def __init__(self, *, os_name: OSName = OSName.MACOS) -> None:
        super().__init__(os_name=os_name)
        self.spoken: list[str] = []
        self.stopped = 0
        self.waits = 0

    def speak(self, text: str, *, os_name: OSName | None = None) -> None:
        del os_name
        self.spoken.append(text)

    def stop(self) -> None:
        self.stopped += 1

    def wait(self, timeout: float | None = None) -> None:
        del timeout
        self.waits += 1


class _FakeTranscriber:
    def __init__(self, transcripts: list[str]) -> None:
        self._items = iter(transcripts)

    def transcribe(self, _samples: bytes) -> str:
        return next(self._items, "")


def _wait_matching_event(
    client: httpx.Client,
    token: str,
    kind: str,
    *,
    state: str | None = None,
    since: int = 0,
    timeout: float = 5.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    cursor = since
    while time.monotonic() < deadline:
        resp = client.get(f"/api/events?since={cursor}", headers={"X-Maxse-Token": token})
        for ev in resp.json()["events"]:
            cursor = ev["index"] + 1
            if ev["kind"] == kind and (state is None or ev.get("state") == state):
                return dict(ev)
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for event {kind!r} state={state!r}")


def test_web_outlook_unconfigured_signin_cancel_conflict_and_signout() -> None:
    app_unconf = WebApp(
        settings=Settings(),
        provider=_DynamicMockProvider(lambda _m, _t: [TextDelta("ok")]),
        registry=ToolRegistry(),
        desktop=DesktopControl(),
        google=GoogleSession(),
        outlook=OutlookSession(),
        token="tok",
    )
    srv_unconf = WebServer(app_unconf)
    srv_unconf.start()
    try:
        with httpx.Client(base_url=srv_unconf.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            st = c.get("/api/status").json()
            assert st["outlook"] == {"configured": False, "signed_in": False, "waiting": False}
            bad = c.post("/api/outlook/signin", json={})
            assert bad.status_code == 400
            assert "MAXSE_MICROSOFT_CLIENT_ID" in bad.json()["error"]
    finally:
        srv_unconf.close()

    def token_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": "secret-outlook-token"})

    outlook = OutlookSession(
        client_id="ms-cid-web",
        http=httpx.Client(transport=httpx.MockTransport(token_handler)),
    )
    allow_redirect = threading.Event()
    opened_urls: list[str] = []

    def fake_browser(url: str) -> None:
        call_num = len(opened_urls) + 1
        opened_urls.append(url)
        if call_num > 1:
            return
        qs = parse_qs(urlparse(url).query)
        redirect_uri = qs["redirect_uri"][0]
        state = qs["state"][0]

        def _drive() -> None:
            allow_redirect.wait(timeout=3.0)
            httpx.get(f"{redirect_uri}?{urlencode({'code': 'ok-code', 'state': state})}")

        threading.Thread(target=_drive, daemon=True).start()

    app = WebApp(
        settings=Settings(),
        provider=_DynamicMockProvider(lambda _m, _t: [TextDelta("ok")]),
        registry=ToolRegistry(),
        desktop=DesktopControl(),
        google=GoogleSession(),
        outlook=outlook,
        token="tok",
        open_browser=fake_browser,
    )
    srv = WebServer(app)
    srv.start()
    try:
        with httpx.Client(base_url=srv.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            assert c.post("/api/outlook/signin", json={}).status_code == 202
            _wait_matching_event(c, "tok", "outlook", state="waiting")
            assert c.post("/api/outlook/signin", json={}).status_code == 409

            allow_redirect.set()
            signed_ev = _wait_matching_event(c, "tok", "outlook", state="signed_in")
            assert "secret-outlook-token" not in str(signed_ev)

            st_after = c.get("/api/status").json()
            assert st_after["outlook"]["signed_in"] is True
            assert "secret-outlook-token" not in str(st_after)

            assert c.post("/api/outlook/signout", json={}).status_code == 200
            _wait_matching_event(c, "tok", "outlook", state="signed_out")
            assert outlook.signed_in() is False

            allow_redirect.clear()
            assert c.post("/api/outlook/signin", json={}).status_code == 202
            _wait_matching_event(c, "tok", "outlook", state="waiting", since=signed_ev["index"] + 1)
            assert c.post("/api/outlook/cancel", json={}).status_code == 200
            _wait_matching_event(
                c, "tok", "outlook", state="cancelled", since=signed_ev["index"] + 1
            )
            allow_redirect.set()
    finally:
        allow_redirect.set()
        srv.close()


def test_web_voice_single_shot_live_stop_speak_and_vision_status() -> None:
    # Unsupported OS refuses /api/voice/speak and reports screen_vision disabled.
    app_other = WebApp(
        settings=Settings(),
        provider=_DynamicMockProvider(lambda _m, _t: [TextDelta("ok")]),
        registry=ToolRegistry(),
        desktop=DesktopControl(),
        google=GoogleSession(),
        speaker=_FakeSpeaker(os_name=OSName.OTHER),
        screen_vision_allowed=False,
        token="tok",
    )
    srv_other = WebServer(app_other)
    srv_other.start()
    try:
        with httpx.Client(base_url=srv_other.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            st = c.get("/api/status").json()
            assert st["voice"]["speak_supported"] is False
            assert st["voice"]["speak_enabled"] is False
            assert st["screen_vision"] == {"allowed": False, "model": None}
            refused = c.post("/api/voice/speak", json={"enabled": True})
            assert refused.status_code == 400
            assert refused.json()["error"] == SPEAK_UNAVAILABLE_MESSAGE
    finally:
        srv_other.close()

    # Supported OS: vision status, speak toggle, single-shot transcript, live loop + stop phrase.
    seen_prompts: list[str] = []
    writes: list[str] = []
    reg = ToolRegistry()
    reg.register(make_write_tool(writes))

    def responder(messages: list[Message], _tools: list[ToolSpec]) -> list[Event]:
        last = messages[-1]
        if last.role == "user":
            seen_prompts.append(last.content)
            if last.content == "yes":
                return [
                    ToolCallRequest(ToolCall(id="v1", name="write_note", arguments={"text": "x"}))
                ]
            return [TextDelta("voice reply")]
        if last.role == "tool":
            return [TextDelta(f"tool:{last.content}")]
        return [TextDelta("done")]

    speaker = _FakeSpeaker(os_name=OSName.MACOS)
    pcm_queue = iter([b"\x01\x00\x00\x00", b"\x02\x00\x00\x00", b"\x03\x00\x00\x00"])
    transcripts = ["draft hello", "hello live", "stop listening"]
    settings = Settings.from_env({"MAXSE_VISION_MODEL": "llava:7b"})

    app = WebApp(
        settings=settings,
        provider=_DynamicMockProvider(responder),
        registry=reg,
        desktop=DesktopControl(),
        google=GoogleSession(),
        speaker=speaker,
        voice_recorder=lambda _cancel: next(pcm_queue, b""),
        transcriber_factory=lambda: _FakeTranscriber(transcripts),
        screen_vision_allowed=True,
        token="tok",
    )
    srv = WebServer(app)
    srv.start()
    try:
        with httpx.Client(base_url=srv.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            st = c.get("/api/status").json()
            assert st["screen_vision"] == {"allowed": True, "model": "llava:7b"}
            assert st["voice"] == {
                "listening": False,
                "live": False,
                "speak_enabled": False,
                "speak_supported": True,
            }

            # Enable spoken replies and verify a normal task speaks its reply.
            assert c.post("/api/voice/speak", json={"enabled": True}).json() == {
                "speak_enabled": True
            }
            assert c.post("/api/task", json={"task": "typed"}).status_code == 202
            done = _wait_for_event(c, "tok", "done")
            assert speaker.spoken == ["voice reply"]

            # Single-shot voice emits transcript for review without auto-calling the model.
            since = done["index"] + 1
            assert c.post("/api/voice/listen", json={"live": False}).status_code == 202
            tr = _wait_matching_event(c, "tok", "voice", state="transcript", since=since)
            assert tr["text"] == "draft hello"
            assert tr["live"] is False
            _wait_matching_event(c, "tok", "voice", state="idle", since=tr["index"] + 1)
            assert seen_prompts == ["typed"]

            # Live voice waits for speaker, runs turn, speaks reply, and stops on stop phrase.
            since = tr["index"] + 1
            assert c.post("/api/voice/listen", json={"live": True}).status_code == 202
            stopped = _wait_matching_event(c, "tok", "voice", state="stopped", since=since)
            assert stopped["text"] == "stop listening"
            assert "hello live" in seen_prompts
            assert speaker.waits >= 1
            assert len(speaker.spoken) == 2

            # Disabling speak calls speaker.stop().
            assert c.post("/api/voice/speak", json={"enabled": False}).json() == {
                "speak_enabled": False
            }
            assert speaker.stopped >= 1
    finally:
        srv.close()

    # Live voice transcript "yes" never auto-approves; /api/voice/stop cancels waiting cleanly.
    gate_speaker = _FakeSpeaker(os_name=OSName.MACOS)
    gate_app = WebApp(
        settings=Settings(),
        provider=_DynamicMockProvider(responder),
        registry=reg,
        desktop=DesktopControl(),
        google=GoogleSession(),
        speaker=gate_speaker,
        voice_recorder=lambda _cancel: b"\x04\x00\x00\x00",
        transcriber_factory=lambda: _FakeTranscriber(["yes"]),
        token="tok",
    )
    gate_srv = WebServer(gate_app)
    gate_srv.start()
    try:
        with httpx.Client(base_url=gate_srv.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            assert c.post("/api/voice/listen", json={"live": True}).status_code == 202
            appr = _wait_for_event(c, "tok", "approval")
            assert appr["tool"] == "write_note"
            assert writes == []
            assert c.post("/api/voice/stop", json={}).status_code == 200
            assert c.post("/api/stop", json={}).status_code == 200
            done_cancel = _wait_for_event(c, "tok", "done", since=appr["index"] + 1)
            assert done_cancel["stopped"] == "cancelled"
            assert writes == []
    finally:
        gate_srv.close()


def test_web_voice_conflict_and_missing_extra_error() -> None:
    release = threading.Event()

    def blocking_recorder(cancel: CancelToken) -> bytes:
        while not cancel.cancelled and not release.wait(timeout=0.02):
            pass
        return b""

    app_block = WebApp(
        settings=Settings(),
        provider=_DynamicMockProvider(lambda _m, _t: [TextDelta("ok")]),
        registry=ToolRegistry(),
        desktop=DesktopControl(),
        google=GoogleSession(),
        speaker=_FakeSpeaker(os_name=OSName.MACOS),
        voice_recorder=blocking_recorder,
        token="tok",
    )
    srv = WebServer(app_block)
    srv.start()
    try:
        with httpx.Client(base_url=srv.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            assert c.post("/api/voice/listen", json={"live": False}).status_code == 202
            assert c.post("/api/voice/listen", json={"live": False}).status_code == 409
            assert c.post("/api/voice/stop", json={}).status_code == 200
            _wait_matching_event(c, "tok", "voice", state="idle")
    finally:
        release.set()
        srv.close()

    def missing_extra() -> _FakeTranscriber:
        raise VoiceExtraMissing("install voice extra")

    app_missing = WebApp(
        settings=Settings(),
        provider=_DynamicMockProvider(lambda _m, _t: [TextDelta("ok")]),
        registry=ToolRegistry(),
        desktop=DesktopControl(),
        google=GoogleSession(),
        speaker=_FakeSpeaker(os_name=OSName.MACOS),
        voice_recorder=lambda _cancel: b"\x01\x00\x00\x00",
        transcriber_factory=missing_extra,
        token="tok",
    )
    srv_missing = WebServer(app_missing)
    srv_missing.start()
    try:
        with httpx.Client(base_url=srv_missing.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            assert c.post("/api/voice/listen", json={"live": False}).status_code == 202
            err = _wait_matching_event(c, "tok", "voice", state="error")
            assert err["text"] == "install voice extra"
    finally:
        srv_missing.close()
