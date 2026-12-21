"""Microsoft Outlook Mail and Calendar connector (public client PKCE)."""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from maxse.connectors.oauth import OAuthError, make_pkce, parse_callback, receive_redirect
from maxse.core.cancel import CancelToken
from maxse.tools.registry import Tool
from maxse.tools.web import readable_text

OUTLOOK_AUTH_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
OUTLOOK_TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0/me"

OUTLOOK_SCOPES: tuple[str, ...] = (
    "Mail.Read",
    "Mail.Send",
    "Calendars.Read",
)

MAX_BODY_CHARS = 8000
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_=-]+$")


class OutlookError(OAuthError):
    """Raised on Microsoft Outlook configuration or OAuth sign-in errors."""


@dataclass
class OutlookSession:
    """In-memory Microsoft Graph OAuth session (no client secret, no disk persistence)."""

    client_id: str | None = None
    http: httpx.Client | None = field(default=None, repr=False)
    access_token: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        http: httpx.Client | None = None,
    ) -> OutlookSession:
        env: Mapping[str, str] = os.environ if environ is None else environ
        client_id = env.get("MAXSE_MICROSOFT_CLIENT_ID", "").strip() or None
        return cls(client_id=client_id, http=http)

    def configured(self) -> bool:
        return bool(self.client_id)

    def signed_in(self) -> bool:
        return bool(self.access_token)

    def sign_out(self) -> None:
        self.access_token = None

    def build_auth_url(self, redirect_uri: str, code_challenge: str, state: str) -> str:
        if not self.client_id:
            raise OutlookError(
                "set MAXSE_MICROSOFT_CLIENT_ID to your Microsoft application ID first"
            )
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "response_mode": "query",
            "scope": " ".join(OUTLOOK_SCOPES),
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
            "prompt": "select_account",
        }
        return f"{OUTLOOK_AUTH_URL}?{urlencode(params)}"

    def sign_in(
        self,
        open_browser: Callable[[str], Any],
        cancel: CancelToken | None = None,
    ) -> None:
        if not self.client_id:
            raise OutlookError(
                "set MAXSE_MICROSOFT_CLIENT_ID to your Microsoft application ID first"
            )
        verifier, challenge = make_pkce()
        state = secrets.token_urlsafe(32)
        query, redirect_uri = receive_redirect(
            open_browser,
            lambda uri: self.build_auth_url(uri, challenge, state),
            cancel,
            "Outlook",
        )
        code = parse_callback(query, state, "Outlook")

        data = {
            "client_id": self.client_id,
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
            "scope": " ".join(OUTLOOK_SCOPES),
        }

        def _exchange(client: httpx.Client) -> str:
            try:
                resp = client.post(OUTLOOK_TOKEN_URL, data=data)
            except httpx.TransportError as exc:
                raise OutlookError("could not reach Microsoft to finish sign-in") from exc
            if resp.status_code >= 400:
                raise OutlookError(f"Microsoft returned HTTP {resp.status_code}")
            payload = resp.json()
            token = payload.get("access_token") if isinstance(payload, dict) else None
            if not isinstance(token, str) or not token:
                raise OutlookError("Microsoft did not return an access token")
            return token

        if self.http is not None:
            self.access_token = _exchange(self.http)
        else:
            with httpx.Client(timeout=30.0) as client:
                self.access_token = _exchange(client)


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


def outlook_tools(session: OutlookSession) -> list[Tool]:
    """Create Outlook Mail and Calendar tools backed by session."""

    def _request(
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if not session.signed_in():
            return None, "error: sign in to Outlook first with /outlook signin"

        headers = {"Authorization": f"Bearer {session.access_token}"}
        if extra_headers:
            headers.update(extra_headers)

        def _send(client: httpx.Client) -> httpx.Response:
            return client.request(method, url, headers=headers, params=params, json=json_body)

        try:
            if session.http is not None:
                resp = _send(session.http)
            else:
                with httpx.Client(timeout=30.0) as client:
                    resp = _send(client)
        except httpx.TransportError:
            return None, "error: could not reach Microsoft"

        if resp.status_code == 401:
            session.sign_out()
            return (
                None,
                "error: the Outlook sign-in has expired. Sign in again with /outlook signin.",
            )
        if resp.status_code == 403:
            return (
                None,
                "error: Microsoft refused access. Check the permissions in docs/outlook-setup.md",
            )
        if resp.status_code >= 400:
            return None, f"error: Microsoft returned HTTP {resp.status_code}"
        if resp.status_code == 202 or not resp.content:
            return {}, None
        data = resp.json()
        return data if isinstance(data, dict) else {}, None

    def outlook_search(args: dict[str, Any], _cancel: CancelToken) -> str:
        raw_query = str(args["query"]).replace('"', " ").strip()
        max_results = int(args.get("max_results", 5))
        data, err = _request(
            "GET",
            f"{GRAPH_BASE_URL}/messages",
            params={
                "$search": f'"{raw_query}"',
                "$top": max_results,
                "$select": "id,subject,from,receivedDateTime",
            },
            extra_headers={"ConsistencyLevel": "eventual"},
        )
        if err is not None or data is None:
            return err or "error: Microsoft request failed"
        items = data.get("value")
        if not isinstance(items, list) or not items:
            return "no messages found"

        lines: list[str] = []
        for item in items[:max_results]:
            if not isinstance(item, dict):
                continue
            msg_id = str(item.get("id", ""))
            subject = str(item.get("subject", ""))
            received = str(item.get("receivedDateTime", ""))
            sender_obj = item.get("from", {})
            email_obj = sender_obj.get("emailAddress", {}) if isinstance(sender_obj, dict) else {}
            sender = str(email_obj.get("address", "")) if isinstance(email_obj, dict) else ""
            lines.append(f"{msg_id} | From: {sender} | Subject: {subject} | Date: {received}")
        return "\n".join(lines) if lines else "no messages found"

    def outlook_read(args: dict[str, Any], _cancel: CancelToken) -> str:
        msg_id = str(args["message_id"])
        if not _validate_id(msg_id):
            return "error: invalid message_id"
        safe_id = quote(msg_id, safe="-_=")
        data, err = _request("GET", f"{GRAPH_BASE_URL}/messages/{safe_id}")
        if err is not None or data is None:
            return err or "error: Microsoft request failed"
        body = data.get("body")
        if not isinstance(body, dict):
            return ""
        content = str(body.get("content", ""))
        if str(body.get("contentType", "")).lower() == "html":
            return readable_text(content)[:MAX_BODY_CHARS]
        return content[:MAX_BODY_CHARS]

    def outlook_send(args: dict[str, Any], _cancel: CancelToken) -> str:
        if not session.signed_in():
            return "error: sign in to Outlook first with /outlook signin"
        to = str(args["to"]).strip()
        subject = str(args["subject"])
        body = str(args["body"])
        problem = _validate_email_fields(to, subject)
        if problem is not None:
            return problem

        payload = {
            "message": {
                "subject": subject,
                "body": {"contentType": "Text", "content": body},
                "toRecipients": [{"emailAddress": {"address": to}}],
            },
            "saveToSentItems": True,
        }
        _, err = _request("POST", f"{GRAPH_BASE_URL}/sendMail", json_body=payload)
        if err is not None:
            return err
        return f"sent email to {to}"

    def outlook_calendar_events(args: dict[str, Any], _cancel: CancelToken) -> str:
        time_min = str(args["time_min"])
        time_max = str(args["time_max"])
        data, err = _request(
            "GET",
            f"{GRAPH_BASE_URL}/calendarView",
            params={
                "startDateTime": time_min,
                "endDateTime": time_max,
                "$top": 20,
                "$select": "subject,start,end",
            },
            extra_headers={"Prefer": 'outlook.timezone="UTC"'},
        )
        if err is not None or data is None:
            return err or "error: Microsoft request failed"
        items = data.get("value")
        if not isinstance(items, list) or not items:
            return "no events found"
        lines: list[str] = []
        for event in items[:20]:
            if not isinstance(event, dict):
                continue
            subject = str(event.get("subject", "(no title)"))
            start = event.get("start", {})
            end = event.get("end", {})
            start_str = start.get("dateTime", "") if isinstance(start, dict) else ""
            end_str = end.get("dateTime", "") if isinstance(end, dict) else ""
            lines.append(f"{start_str} - {end_str}: {subject}")
        return "\n".join(lines) if lines else "no events found"

    return [
        Tool(
            name="outlook_search",
            description="Search Outlook messages and return metadata.",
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
            handler=outlook_search,
        ),
        Tool(
            name="outlook_read",
            description="Read the body of an Outlook message as plain text.",
            parameters={
                "type": "object",
                "properties": {"message_id": {"type": "string"}},
                "required": ["message_id"],
                "additionalProperties": False,
            },
            risk="read",
            sensitive=True,
            handler=outlook_read,
        ),
        Tool(
            name="outlook_send",
            description="Send a plain-text email via Outlook.",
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
            handler=outlook_send,
        ),
        Tool(
            name="outlook_calendar_events",
            description="List Outlook calendar events between two UTC times.",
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
            handler=outlook_calendar_events,
        ),
    ]
