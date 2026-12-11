"""Google Gmail and Calendar connector (in-memory OAuth session)."""

from __future__ import annotations

import base64
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode

import httpx

from maxse.connectors.oauth import OAuthError, make_pkce, parse_callback, receive_redirect
from maxse.core.cancel import CancelToken
from maxse.tools.registry import Tool
from maxse.tools.web import readable_text

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_BASE_URL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR_BASE_URL = "https://www.googleapis.com/calendar/v3"

GOOGLE_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.readonly",
)

MAX_BODY_CHARS = 8000
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class GoogleError(OAuthError):
    """Raised on Google configuration or OAuth sign-in errors."""


@dataclass
class GoogleSession:
    """In-memory Google OAuth session (no disk persistence)."""

    client_id: str | None = None
    client_secret: str | None = field(default=None, repr=False)
    http: httpx.Client | None = field(default=None, repr=False)
    access_token: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        http: httpx.Client | None = None,
    ) -> GoogleSession:
        env: Mapping[str, str] = os.environ if environ is None else environ
        client_id = env.get("MAXSE_GOOGLE_CLIENT_ID", "").strip() or None
        client_secret = env.get("MAXSE_GOOGLE_CLIENT_SECRET", "").strip() or None
        return cls(client_id=client_id, client_secret=client_secret, http=http)

    def configured(self) -> bool:
        return bool(self.client_id)

    def signed_in(self) -> bool:
        return bool(self.access_token)

    def sign_out(self) -> None:
        self.access_token = None

    def build_auth_url(self, redirect_uri: str, code_challenge: str, state: str) -> str:
        if not self.client_id:
            raise GoogleError("set MAXSE_GOOGLE_CLIENT_ID to your Google OAuth client ID first")
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(GOOGLE_SCOPES),
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
            "access_type": "online",
            "prompt": "consent",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    def sign_in(
        self,
        open_browser: Callable[[str], Any],
        cancel: CancelToken | None = None,
    ) -> None:
        if not self.client_id:
            raise GoogleError("set MAXSE_GOOGLE_CLIENT_ID to your Google OAuth client ID first")
        import secrets

        verifier, challenge = make_pkce()
        state = secrets.token_urlsafe(32)
        query, redirect_uri = receive_redirect(
            open_browser,
            lambda uri: self.build_auth_url(uri, challenge, state),
            cancel,
            "Google",
        )
        code = parse_callback(query, state, "Google")

        data: dict[str, str] = {
            "client_id": self.client_id,
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
        if self.client_secret:
            data["client_secret"] = self.client_secret

        def _exchange(client: httpx.Client) -> str:
            try:
                resp = client.post(GOOGLE_TOKEN_URL, data=data)
            except httpx.TransportError as exc:
                raise GoogleError("could not reach Google to finish sign-in") from exc
            if resp.status_code >= 400:
                raise GoogleError(f"Google returned HTTP {resp.status_code}")
            payload = resp.json()
            token = payload.get("access_token") if isinstance(payload, dict) else None
            if not isinstance(token, str) or not token:
                raise GoogleError("Google did not return an access token")
            return token

        if self.http is not None:
            self.access_token = _exchange(self.http)
        else:
            with httpx.Client(timeout=30.0) as client:
                self.access_token = _exchange(client)


def _decode_b64url(data: str) -> str:
    padded = data + "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")


def _extract_gmail_body(payload: dict[str, Any]) -> str:
    mime = str(payload.get("mimeType", "")).lower()
    body = payload.get("body")
    if mime == "text/plain" and isinstance(body, dict) and isinstance(body.get("data"), str):
        return _decode_b64url(body["data"])

    parts = payload.get("parts")
    if isinstance(parts, list):
        for part in parts:
            if isinstance(part, dict):
                found = _extract_gmail_body(part)
                if found:
                    return found

    if mime == "text/html" and isinstance(body, dict) and isinstance(body.get("data"), str):
        return readable_text(_decode_b64url(body["data"]))

    if isinstance(body, dict) and isinstance(body.get("data"), str):
        return _decode_b64url(body["data"])
    return ""


def _validate_id(raw: str) -> str | None:
    if not _SAFE_ID_RE.fullmatch(raw):
        return None
    return raw


def _validate_email_fields(to: str, subject: str) -> str | None:
    if "\r" in to or "\n" in to or "@" not in to.strip():
        return "error: recipient must be a valid email address without line breaks"
    if "\r" in subject or "\n" in subject:
        return "error: subject must not contain line breaks"
    return None


def google_tools(session: GoogleSession) -> list[Tool]:
    """Create Gmail and Google Calendar tools backed by session."""

    def _request(
        method: str,
        url: str,
        *,
        params: Any = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if not session.signed_in():
            return None, "error: sign in to Google first with /google signin"

        headers = {"Authorization": f"Bearer {session.access_token}"}

        def _send(client: httpx.Client) -> httpx.Response:
            return client.request(method, url, headers=headers, params=params, json=json_body)

        try:
            if session.http is not None:
                resp = _send(session.http)
            else:
                with httpx.Client(timeout=30.0) as client:
                    resp = _send(client)
        except httpx.TransportError:
            return None, "error: could not reach Google"

        if resp.status_code == 401:
            session.sign_out()
            return None, "error: the Google sign-in has expired. Sign in again with /google signin."
        if resp.status_code >= 400:
            return None, f"error: Google returned HTTP {resp.status_code}"
        data = resp.json() if resp.content else {}
        return data if isinstance(data, dict) else {}, None

    def gmail_search(args: dict[str, Any], _cancel: CancelToken) -> str:
        query = str(args["query"])
        max_results = int(args.get("max_results", 5))
        data, err = _request(
            "GET",
            f"{GMAIL_BASE_URL}/messages",
            params={"q": query, "maxResults": max_results},
        )
        if err is not None or data is None:
            return err or "error: Google request failed"

        messages = data.get("messages")
        if not isinstance(messages, list) or not messages:
            return "no messages found"

        lines: list[str] = []
        for item in messages[:max_results]:
            if not isinstance(item, dict):
                continue
            msg_id = str(item.get("id", ""))
            if not _validate_id(msg_id):
                continue
            meta, meta_err = _request(
                "GET",
                f"{GMAIL_BASE_URL}/messages/{msg_id}",
                params=[
                    ("format", "metadata"),
                    ("metadataHeaders", "From"),
                    ("metadataHeaders", "Subject"),
                    ("metadataHeaders", "Date"),
                ],
            )
            if meta_err is not None or meta is None:
                return meta_err or "error: Google request failed"
            payload = meta.get("payload", {})
            raw_headers = payload.get("headers", []) if isinstance(payload, dict) else []
            hdrs: dict[str, str] = {}
            if isinstance(raw_headers, list):
                for h in raw_headers:
                    if isinstance(h, dict) and "name" in h and "value" in h:
                        hdrs[str(h["name"])] = str(h["value"])
            lines.append(
                f"{msg_id} | From: {hdrs.get('From', '')} | "
                f"Subject: {hdrs.get('Subject', '')} | Date: {hdrs.get('Date', '')}"
            )
        return "\n".join(lines) if lines else "no messages found"

    def gmail_read(args: dict[str, Any], _cancel: CancelToken) -> str:
        msg_id = str(args["message_id"])
        if not _validate_id(msg_id):
            return "error: invalid message_id"
        data, err = _request(
            "GET",
            f"{GMAIL_BASE_URL}/messages/{msg_id}",
            params={"format": "full"},
        )
        if err is not None or data is None:
            return err or "error: Google request failed"
        payload = data.get("payload")
        if not isinstance(payload, dict):
            return ""
        return _extract_gmail_body(payload)[:MAX_BODY_CHARS]

    def gmail_send(args: dict[str, Any], _cancel: CancelToken) -> str:
        if not session.signed_in():
            return "error: sign in to Google first with /google signin"
        to = str(args["to"]).strip()
        subject = str(args["subject"])
        body = str(args["body"])
        problem = _validate_email_fields(to, subject)
        if problem is not None:
            return problem

        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        _, err = _request("POST", f"{GMAIL_BASE_URL}/messages/send", json_body={"raw": raw})
        if err is not None:
            return err
        return f"sent email to {to}"

    def calendar_events(args: dict[str, Any], _cancel: CancelToken) -> str:
        time_min = str(args["time_min"])
        time_max = str(args["time_max"])
        data, err = _request(
            "GET",
            f"{CALENDAR_BASE_URL}/calendars/primary/events",
            params={
                "timeMin": time_min,
                "timeMax": time_max,
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": 20,
            },
        )
        if err is not None or data is None:
            return err or "error: Google request failed"
        items = data.get("items")
        if not isinstance(items, list) or not items:
            return "no events found"
        lines: list[str] = []
        for event in items[:20]:
            if not isinstance(event, dict):
                continue
            summary = str(event.get("summary", "(no title)"))
            start = event.get("start", {})
            end = event.get("end", {})
            start_str = start.get("dateTime") or start.get("date") or ""
            end_str = end.get("dateTime") or end.get("date") or ""
            lines.append(f"{start_str} - {end_str}: {summary}")
        return "\n".join(lines) if lines else "no events found"

    return [
        Tool(
            name="gmail_search",
            description="Search Gmail messages and return metadata (From, Subject, Date).",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "minimum": 1, "maximum": 10},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            risk="read",
            sensitive=True,
            handler=gmail_search,
        ),
        Tool(
            name="gmail_read",
            description="Read the plain-text body of a Gmail message.",
            parameters={
                "type": "object",
                "properties": {"message_id": {"type": "string"}},
                "required": ["message_id"],
                "additionalProperties": False,
            },
            risk="read",
            sensitive=True,
            handler=gmail_read,
        ),
        Tool(
            name="gmail_send",
            description="Send a plain-text email via Gmail.",
            parameters={
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
                "additionalProperties": False,
            },
            risk="external",
            handler=gmail_send,
        ),
        Tool(
            name="calendar_events",
            description="List upcoming events from the primary Google Calendar.",
            parameters={
                "type": "object",
                "properties": {
                    "time_min": {"type": "string"},
                    "time_max": {"type": "string"},
                },
                "required": ["time_min", "time_max"],
                "additionalProperties": False,
            },
            risk="read",
            sensitive=True,
            handler=calendar_events,
        ),
    ]
