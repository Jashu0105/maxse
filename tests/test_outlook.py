"""Tests for Microsoft Outlook OAuth PKCE sign-in, Mail, and Calendar tools."""

from __future__ import annotations

import json
import threading
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import pytest

from maxse.connectors.outlook import OUTLOOK_SCOPES, OutlookError, OutlookSession, outlook_tools
from maxse.core.cancel import CancelToken
from maxse.tools.registry import ToolRegistry


def test_outlook_auth_url_and_real_loopback_signin() -> None:
    missing = OutlookSession()
    with pytest.raises(OutlookError, match="MAXSE_MICROSOFT_CLIENT_ID"):
        missing.sign_in(lambda _u: None)

    url = OutlookSession(client_id="ms-app-1").build_auth_url(
        "http://127.0.0.1:8080/callback", "chal", "st"
    )
    qs = parse_qs(urlparse(url).query)
    assert qs["scope"] == [" ".join(OUTLOOK_SCOPES)]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["response_mode"] == ["query"]

    def token_handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        assert "client_secret" not in body
        return httpx.Response(200, json={"access_token": "ms-tok"})

    session = OutlookSession(
        client_id="ms-app-1",
        http=httpx.Client(transport=httpx.MockTransport(token_handler)),
    )

    statuses: list[int] = []
    threads: list[threading.Thread] = []

    def visit_local(auth_url: str) -> None:
        q = parse_qs(urlparse(auth_url).query)
        redirect_uri = q["redirect_uri"][0]
        state = q["state"][0]

        def _hit() -> None:
            resp = httpx.get(f"{redirect_uri}?{urlencode({'code': 'ms-code', 'state': state})}")
            statuses.append(resp.status_code)

        t = threading.Thread(target=_hit, daemon=True)
        threads.append(t)
        t.start()

    session.sign_in(visit_local)
    threads[0].join(timeout=2.0)
    assert statuses == [200]
    assert session.signed_in() is True


def test_outlook_tools_and_403_message() -> None:
    seen_headers: list[dict[str, str]] = []
    sent_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        path = request.url.path
        if path.endswith("/messages") and request.method == "GET":
            assert request.headers.get("consistencylevel") == "eventual"
            search_param = parse_qs(urlparse(str(request.url)).query)["$search"][0]
            assert search_param == '"hello world"'
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "id": "m1",
                            "subject": "Quarterly",
                            "from": {"emailAddress": {"address": "boss@example.com"}},
                            "receivedDateTime": "2026-12-11T08:00:00Z",
                        }
                    ]
                },
            )
        if path.endswith("/messages/m1") or path.endswith("/messages/AAMkAGI2AAA="):
            return httpx.Response(
                200,
                json={"body": {"contentType": "html", "content": "<p>Hello <b>Outlook</b></p>"}},
            )
        if path.endswith("/messages/forbidden"):
            return httpx.Response(403, json={"error": {"code": "ErrorAccessDenied"}})
        if path.endswith("/sendMail"):
            sent_bodies.append(json.loads(request.content.decode()))
            return httpx.Response(202)
        if path.endswith("/calendarView"):
            assert 'outlook.timezone="UTC"' in request.headers.get("prefer", "")
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "subject": "Design Review",
                            "start": {"dateTime": "2026-12-11T15:00:00"},
                            "end": {"dateTime": "2026-12-11T16:00:00"},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    session = OutlookSession(
        client_id="ms-app",
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    reg = ToolRegistry()
    for t in outlook_tools(session):
        reg.register(t)

    for name, args in [
        ("outlook_search", {"query": "hello"}),
        ("outlook_read", {"message_id": "m1"}),
        ("outlook_send", {"to": "a@b.com", "subject": "S", "body": "B"}),
        (
            "outlook_calendar_events",
            {"time_min": "2026-12-11T00:00:00Z", "time_max": "2026-12-12T00:00:00Z"},
        ),
    ]:
        tool = reg.get(name)
        assert tool is not None
        assert "sign in to Outlook first" in reg.run(tool, args, CancelToken())
        if name == "outlook_send":
            assert tool.risk == "external"
        else:
            assert tool.risk == "read" and tool.sensitive is True

    session.access_token = "tok"

    search_out = reg.run(reg.get("outlook_search"), {"query": 'hello"world'}, CancelToken())  # type: ignore[arg-type]
    assert "Quarterly" in search_out

    read_out = reg.run(reg.get("outlook_read"), {"message_id": "m1"}, CancelToken())  # type: ignore[arg-type]
    assert read_out == "Hello Outlook"

    calls_before = len(seen_headers)
    padded_out = reg.run(
        reg.get("outlook_read"),  # type: ignore[arg-type]
        {"message_id": "AAMkAGI2AAA="},
        CancelToken(),
    )
    assert padded_out == "Hello Outlook"
    assert len(seen_headers) == calls_before + 1

    calls_before_invalid = len(seen_headers)
    for bad_id in ("../x", "a/b", "a!b"):
        assert "invalid message_id" in reg.run(
            reg.get("outlook_read"),  # type: ignore[arg-type]
            {"message_id": bad_id},
            CancelToken(),
        )
    assert len(seen_headers) == calls_before_invalid
    assert "docs/outlook-setup.md" in reg.run(
        reg.get("outlook_read"),  # type: ignore[arg-type]
        {"message_id": "forbidden"},
        CancelToken(),
    )

    assert "error:" in reg.run(
        reg.get("outlook_send"),  # type: ignore[arg-type]
        {"to": "not-an-email", "subject": "Hi", "body": "Text"},
        CancelToken(),
    )
    assert "error:" in reg.run(
        reg.get("outlook_send"),  # type: ignore[arg-type]
        {"to": "a@b.com", "subject": "Line\nBreak", "body": "Text"},
        CancelToken(),
    )
    assert (
        reg.run(
            reg.get("outlook_send"),  # type: ignore[arg-type]
            {"to": "a@b.com", "subject": "Subj", "body": "Body"},
            CancelToken(),
        )
        == "sent email to a@b.com"
    )
    assert sent_bodies[0]["message"]["toRecipients"][0]["emailAddress"]["address"] == "a@b.com"
    assert sent_bodies[0]["saveToSentItems"] is True

    cal_out = reg.run(
        reg.get("outlook_calendar_events"),  # type: ignore[arg-type]
        {"time_min": "2026-12-11T00:00:00Z", "time_max": "2026-12-12T00:00:00Z"},
        CancelToken(),
    )
    assert "Design Review" in cal_out
