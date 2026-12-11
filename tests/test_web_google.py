"""Tests for Google sign-in inside the local web interface."""

from __future__ import annotations

import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from maxse.connectors.google import GoogleSession
from maxse.core.settings import Settings
from maxse.models.mock import MockProvider
from maxse.tools.desktop import DesktopControl
from maxse.tools.registry import ToolRegistry
from maxse.ui.web.server import WebApp, WebServer


def _wait_google_state(
    client: httpx.Client,
    token: str,
    target_state: str,
    *,
    since: int = 0,
) -> dict[str, Any]:
    deadline = time.monotonic() + 5.0
    cursor = since
    while time.monotonic() < deadline:
        events = client.get(f"/api/events?since={cursor}", headers={"X-Maxse-Token": token}).json()[
            "events"
        ]
        for ev in events:
            cursor = ev["index"] + 1
            if ev["kind"] == "google" and ev["state"] == target_state:
                return dict(ev)
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for google state {target_state!r}")


def test_web_google_unconfigured_signin_cancel_conflict_favicon_and_signout() -> None:
    # Unconfigured Google client ID is refused with 400.
    app_unconf = WebApp(
        settings=Settings(),
        provider=MockProvider([]),
        registry=ToolRegistry(),
        desktop=DesktopControl(),
        google=GoogleSession(),
        token="tok",
    )
    srv_unconf = WebServer(app_unconf)
    srv_unconf.start()
    try:
        with httpx.Client(base_url=srv_unconf.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            st = c.get("/api/status").json()
            assert st["google"] == {"configured": False, "signed_in": False, "waiting": False}
            bad = c.post("/api/google/signin", json={})
            assert bad.status_code == 400
            assert "MAXSE_GOOGLE_CLIENT_ID" in bad.json()["error"]
    finally:
        srv_unconf.close()

    # Configured Google sign-in: favicon does not end sign-in, token stays hidden, signout clears.
    def token_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": "super-secret-oauth-token"})

    google = GoogleSession(
        client_id="cid-web",
        http=httpx.Client(transport=httpx.MockTransport(token_handler)),
    )
    opened_urls: list[str] = []
    allow_redirect = threading.Event()
    browser_statuses: list[int] = []

    def fake_browser(url: str) -> None:
        call_num = len(opened_urls) + 1
        opened_urls.append(url)
        if call_num > 1:
            return
        qs = parse_qs(urlparse(url).query)
        redirect_uri = qs["redirect_uri"][0]
        state = qs["state"][0]
        base = redirect_uri.rsplit("/callback", 1)[0]

        def _drive() -> None:
            # Favicon request must return 404 and NOT end sign-in.
            fav = httpx.get(f"{base}/favicon.ico")
            browser_statuses.append(fav.status_code)
            allow_redirect.wait(timeout=3.0)
            cb = httpx.get(f"{redirect_uri}?{urlencode({'code': 'ok-code', 'state': state})}")
            browser_statuses.append(cb.status_code)

        threading.Thread(target=_drive, daemon=True).start()

    app = WebApp(
        settings=Settings(),
        provider=MockProvider([]),
        registry=ToolRegistry(),
        desktop=DesktopControl(),
        google=google,
        token="tok",
        open_browser=fake_browser,
    )
    srv = WebServer(app)
    srv.start()
    try:
        with httpx.Client(base_url=srv.base_url, headers={"X-Maxse-Token": "tok"}) as c:
            assert c.post("/api/google/signin", json={}).status_code == 202
            _wait_google_state(c, "tok", "waiting")
            # Second sign-in while waiting returns 409.
            assert c.post("/api/google/signin", json={}).status_code == 409

            allow_redirect.set()
            signed_ev = _wait_google_state(c, "tok", "signed_in")
            assert "super-secret-oauth-token" not in str(signed_ev)

            st_after = c.get("/api/status").json()
            assert st_after["google"]["signed_in"] is True
            assert "super-secret-oauth-token" not in str(st_after)

            assert c.post("/api/google/signout", json={}).status_code == 200
            _wait_google_state(c, "tok", "signed_out")
            assert google.signed_in() is False

            # Cancel stops a waiting sign-in.
            allow_redirect.clear()
            assert c.post("/api/google/signin", json={}).status_code == 202
            _wait_google_state(c, "tok", "waiting", since=signed_ev["index"] + 1)
            assert c.post("/api/google/cancel", json={}).status_code == 200
            _wait_google_state(c, "tok", "cancelled", since=signed_ev["index"] + 1)
            allow_redirect.set()
    finally:
        allow_redirect.set()
        srv.close()
