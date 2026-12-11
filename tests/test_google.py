"""Tests for Google OAuth PKCE loopback sign-in, Gmail, and Calendar tools."""

from __future__ import annotations

import base64
import json
import threading
from email import message_from_bytes
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import pytest

from maxse.connectors.google import GOOGLE_SCOPES, GoogleError, GoogleSession, google_tools
from maxse.connectors.oauth import OAuthError, parse_callback, pkce_challenge
from maxse.core.cancel import CancelToken
from maxse.tools.registry import ToolRegistry


def test_pkce_rfc7636_vector() -> None:
    assert (
        pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )


def test_auth_url_scopes_pkce_and_state_validation() -> None:
    session = GoogleSession(client_id="cid-123")
    url = session.build_auth_url("http://127.0.0.1:9999/callback", "chal", "st-1")
    qs = parse_qs(urlparse(url).query)
    assert qs["scope"] == [" ".join(GOOGLE_SCOPES)]
    assert qs["code_challenge"] == ["chal"]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["state"] == ["st-1"]

    with pytest.raises(OAuthError, match="state"):
        parse_callback({"code": ["c"], "state": ["wrong"]}, "st-1", "Google")
    assert parse_callback({"code": ["c"], "state": ["st-1"]}, "st-1", "Google") == "c"


def test_real_loopback_signin_client_id_required_and_repr_hides_secret() -> None:
    missing = GoogleSession()
    with pytest.raises(GoogleError, match="MAXSE_GOOGLE_CLIENT_ID"):
        missing.sign_in(lambda _u: None)

    def token_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "oauth2.googleapis.com"
        return httpx.Response(200, json={"access_token": "tok-secret-xyz"})

    session = GoogleSession(
        client_id="cid-123",
        client_secret="sec-xyz",
        http=httpx.Client(transport=httpx.MockTransport(token_handler)),
    )

    statuses: list[int] = []
    threads: list[threading.Thread] = []

    def visit_local(auth_url: str) -> None:
        qs = parse_qs(urlparse(auth_url).query)
        redirect_uri = qs["redirect_uri"][0]
        state = qs["state"][0]
        assert redirect_uri.startswith("http://127.0.0.1:")

        def _hit() -> None:
            resp = httpx.get(f"{redirect_uri}?{urlencode({'code': 'auth-code', 'state': state})}")
            statuses.append(resp.status_code)

        t = threading.Thread(target=_hit, daemon=True)
        threads.append(t)
        t.start()

    session.sign_in(visit_local)
    threads[0].join(timeout=2.0)
    assert statuses == [200]
    assert session.signed_in() is True
    assert "tok-secret-xyz" not in repr(session)
    assert "sec-xyz" not in repr(session)


def test_gmail_and_calendar_tools() -> None:
    sent_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/messages") and request.method == "GET":
            return httpx.Response(200, json={"messages": [{"id": "msg_1"}]})
        if path.endswith("/messages/msg_1"):
            if "format=metadata" in str(request.url):
                return httpx.Response(
                    200,
                    json={
                        "payload": {
                            "headers": [
                                {"name": "From", "value": "alice@example.com"},
                                {"name": "Subject", "value": "Hello"},
                                {"name": "Date", "value": "Fri, 11 Dec 2026 10:00:00 +0000"},
                            ]
                        }
                    },
                )
            encoded = base64.urlsafe_b64encode(b"Body line 1").decode("ascii")
            return httpx.Response(
                200,
                json={"payload": {"mimeType": "text/plain", "body": {"data": encoded}}},
            )
        if path.endswith("/messages/send"):
            sent_payloads.append(json.loads(request.content.decode()))
            return httpx.Response(200, json={"id": "sent_1"})
        if path.endswith("/calendars/primary/events"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "summary": "Standup",
                            "start": {"dateTime": "2026-12-11T09:00:00Z"},
                            "end": {"dateTime": "2026-12-11T09:30:00Z"},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    session = GoogleSession(
        client_id="cid",
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    reg = ToolRegistry()
    for t in google_tools(session):
        reg.register(t)

    for name, args in [
        ("gmail_search", {"query": "hello"}),
        ("gmail_read", {"message_id": "msg_1"}),
        ("gmail_send", {"to": "b@example.com", "subject": "Hi", "body": "Text"}),
        (
            "calendar_events",
            {"time_min": "2026-12-11T00:00:00Z", "time_max": "2026-12-12T00:00:00Z"},
        ),
    ]:
        tool = reg.get(name)
        assert tool is not None
        assert "sign in to Google first" in reg.run(tool, args, CancelToken())
        if name == "gmail_send":
            assert tool.risk == "external"
        else:
            assert tool.risk == "read" and tool.sensitive is True

    session.access_token = "tok"

    search_out = reg.run(reg.get("gmail_search"), {"query": "hello"}, CancelToken())  # type: ignore[arg-type]
    assert "alice@example.com" in search_out
    assert "Hello" in search_out

    assert reg.run(reg.get("gmail_read"), {"message_id": "msg_1"}, CancelToken()) == "Body line 1"  # type: ignore[arg-type]
    assert "invalid message_id" in reg.run(
        reg.get("gmail_read"),  # type: ignore[arg-type]
        {"message_id": "../other"},
        CancelToken(),
    )

    assert "error:" in reg.run(
        reg.get("gmail_send"),  # type: ignore[arg-type]
        {"to": "bad\n@example.com", "subject": "Hi", "body": "Body"},
        CancelToken(),
    )
    assert "error:" in reg.run(
        reg.get("gmail_send"),  # type: ignore[arg-type]
        {"to": "b@example.com", "subject": "Bad\r\nHeader", "body": "Body"},
        CancelToken(),
    )
    assert (
        reg.run(
            reg.get("gmail_send"),  # type: ignore[arg-type]
            {"to": "b@example.com", "subject": "Plain Subj", "body": "Body text"},
            CancelToken(),
        )
        == "sent email to b@example.com"
    )

    raw_b64 = sent_payloads[0]["raw"]
    raw_bytes = base64.urlsafe_b64decode(raw_b64 + "=" * ((4 - len(raw_b64) % 4) % 4))
    parsed_email = message_from_bytes(raw_bytes)
    assert parsed_email["To"] == "b@example.com"
    assert parsed_email["Subject"] == "Plain Subj"

    cal_out = reg.run(
        reg.get("calendar_events"),  # type: ignore[arg-type]
        {"time_min": "2026-12-11T00:00:00Z", "time_max": "2026-12-12T00:00:00Z"},
        CancelToken(),
    )
    assert "Standup" in cal_out
