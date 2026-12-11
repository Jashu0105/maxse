"""Shared OAuth 2.0 + PKCE loopback redirect flow."""

from __future__ import annotations

import base64
import hashlib
import html
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from maxse.core.cancel import CancelToken

CALLBACK_PATH = "/callback"
POLL_SECONDS = 0.5
SIGN_IN_TIMEOUT_SECONDS = 300.0
DONE_PAGE = (
    "<!doctype html><html><body>"
    "<p>Signed in. You can close this window and return to Maxse.</p>"
    "</body></html>"
)


class OAuthError(Exception):
    """Raised when an OAuth sign-in flow fails or is declined."""


def pkce_challenge(verifier: str) -> str:
    """Compute the RFC 7636 S256 code challenge for a PKCE verifier."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def make_pkce() -> tuple[str, str]:
    """Generate a random PKCE (verifier, challenge) pair."""
    verifier = secrets.token_urlsafe(64)
    return verifier, pkce_challenge(verifier)


def _first_param(query: Mapping[str, Sequence[str]] | Mapping[str, str], key: str) -> str:
    value = query.get(key)
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return value[0] if value else ""


def parse_callback(
    query: Mapping[str, Sequence[str]] | Mapping[str, str],
    expected_state: str,
    provider: str,
) -> str:
    """Validate OAuth callback query parameters and return the authorization code."""
    if _first_param(query, "error"):
        raise OAuthError(f"{provider} did not approve the sign-in")

    actual_state = _first_param(query, "state")
    if not actual_state or not secrets.compare_digest(actual_state, expected_state):
        raise OAuthError(f"{provider} sign-in state did not match")

    code = _first_param(query, "code")
    if not code:
        raise OAuthError(f"{provider} did not return a sign-in code")
    return code


def receive_redirect(
    open_browser: Callable[[str], Any],
    build_url: Callable[[str], str],
    cancel: CancelToken | None,
    provider: str,
    *,
    timeout_seconds: float = SIGN_IN_TIMEOUT_SECONDS,
) -> tuple[dict[str, list[str]], str]:
    """Listen on 127.0.0.1:0/callback until the OAuth redirect arrives."""
    captured: list[dict[str, list[str]]] = []

    class CallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != CALLBACK_PATH:
                body = b"Not found"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            query = parse_qs(parsed.query, keep_blank_values=True)
            captured.append(query)
            if "error" in query:
                msg = html.escape(
                    f"{provider} sign-in was not completed. You can close this window."
                )
                page = f"<!doctype html><html><body><p>{msg}</p></body></html>".encode()
            else:
                page = DONE_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

    server = HTTPServer(("127.0.0.1", 0), CallbackHandler)
    server.timeout = POLL_SECONDS
    port = int(server.server_address[1])
    redirect_uri = f"http://127.0.0.1:{port}{CALLBACK_PATH}"

    try:
        open_browser(build_url(redirect_uri))
        deadline = time.monotonic() + timeout_seconds
        while not captured:
            if cancel is not None:
                cancel.check()
            if time.monotonic() >= deadline:
                raise OAuthError(f"the {provider} sign-in timed out")
            server.handle_request()
        return captured[0], redirect_uri
    finally:
        server.server_close()
