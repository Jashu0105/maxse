"""Local-only WSGI web interface for Maxse."""

from __future__ import annotations

import hmac
import json
import secrets
import threading
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from maxse.connectors.google import GoogleError, GoogleSession
from maxse.core.agent import run_task
from maxse.core.cancel import CancelToken
from maxse.core.settings import Settings
from maxse.models.base import Message, Provider, ProviderError
from maxse.safety.approval import Action, Check
from maxse.tools.browser import BrowserSession
from maxse.tools.desktop import DesktopControl, sync_desktop_tools
from maxse.tools.registry import ToolRegistry

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY_BYTES = 64_000
CSP_HEADER = (
    "default-src 'self'; "
    "style-src 'self'; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "img-src 'self' data:; "
    "frame-ancestors 'none'; "
    "base-uri 'none'"
)

_STATIC_FILES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
}


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


@dataclass
class _PendingApproval:
    event: threading.Event = field(default_factory=threading.Event)
    decision: bool | None = None


class WebApp:
    """In-memory WSGI application exposing the local Maxse chat UI and JSON API."""

    def __init__(
        self,
        *,
        settings: Settings,
        provider: Provider,
        registry: ToolRegistry,
        desktop: DesktopControl,
        google: GoogleSession,
        browser: BrowserSession | None = None,
        checks: tuple[Check, ...] = (),
        dry_run: bool = False,
        token: str | None = None,
        open_browser: Callable[[str], Any] | None = None,
    ) -> None:
        self.settings = settings
        self.provider = provider
        self.registry = registry
        self.desktop = desktop
        self.google = google
        self.browser = browser
        self.checks = checks
        self.dry_run = dry_run
        self.token = secrets.token_urlsafe(24) if token is None else token
        self._open_browser: Callable[[str], Any] = (
            webbrowser.open if open_browser is None else open_browser
        )

        self._lock = threading.Lock()
        self._history: list[Message] = []
        self._events: list[dict[str, Any]] = []
        self._busy = False
        self._cancel: CancelToken | None = None
        self._pending: dict[str, _PendingApproval] = {}
        self._google_waiting = False
        self._google_cancel: CancelToken | None = None

    def stop(self) -> None:
        """Cancel any active task and deny all pending approvals."""
        with self._lock:
            if self._cancel is not None:
                self._cancel.cancel()
            for pending in self._pending.values():
                pending.decision = False
                pending.event.set()

    def _publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            idx = len(self._events)
            entry = {"index": idx, **event}
            self._events.append(entry)

    def _security_headers(self, content_type: str) -> list[tuple[str, str]]:
        return [
            ("Content-Type", content_type),
            ("Content-Security-Policy", CSP_HEADER),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
        ]

    def _respond_json(
        self,
        start_response: Callable[..., Any],
        status: str,
        payload: dict[str, Any],
    ) -> list[bytes]:
        body = json.dumps(payload).encode("utf-8")
        headers = self._security_headers("application/json; charset=utf-8")
        headers.append(("Content-Length", str(len(body))))
        start_response(status, headers)
        return [body]

    def _respond_text(
        self,
        start_response: Callable[..., Any],
        status: str,
        text: str,
        content_type: str = "text/plain; charset=utf-8",
    ) -> list[bytes]:
        body = text.encode("utf-8")
        headers = self._security_headers(content_type)
        headers.append(("Content-Length", str(len(body))))
        start_response(status, headers)
        return [body]

    def _valid_host(self, environ: dict[str, Any]) -> bool:
        raw_host = str(environ.get("HTTP_HOST", "")).strip().lower()
        if not raw_host:
            return False
        hostname = raw_host.split(":", 1)[0]
        return hostname in {"127.0.0.1", "localhost"}

    def _read_json_body(
        self,
        environ: dict[str, Any],
        *,
        allow_empty: bool = False,
    ) -> tuple[dict[str, Any] | None, str | None]:
        raw_len = environ.get("CONTENT_LENGTH", "")
        if raw_len:
            try:
                content_length = int(raw_len)
            except ValueError:
                return None, "invalid content length"
            if content_length < 0 or content_length > MAX_BODY_BYTES:
                return None, "request body too large"
        else:
            content_length = MAX_BODY_BYTES + 1

        stream = environ.get("wsgi.input")
        raw_bytes = b"" if stream is None else stream.read(min(content_length, MAX_BODY_BYTES + 1))

        if len(raw_bytes) > MAX_BODY_BYTES:
            return None, "request body too large"
        if not raw_bytes.strip():
            if allow_empty:
                return {}, None
            return None, "request body must be a JSON object"
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, "request body must be valid JSON"
        if not isinstance(parsed, dict):
            return None, "request body must be a JSON object"
        return parsed, None

    def _make_sink_and_gate(self, cancel: CancelToken) -> tuple[Any, Any]:
        app = self

        class _WebSink:
            def on_text(self, text: str) -> None:
                app._publish({"kind": "text", "text": text})

            def on_step(self, message: str) -> None:
                app._publish({"kind": "step", "text": message})

        class _WebGate:
            def approve(self, action: Action) -> bool:
                approval_id = secrets.token_hex(8)
                pending = _PendingApproval()
                with app._lock:
                    if cancel.cancelled:
                        return False
                    app._pending[approval_id] = pending

                app._publish(
                    {
                        "kind": "approval",
                        "id": approval_id,
                        "tool": action.tool,
                        "risk": action.risk,
                        "summary": action.summary,
                    }
                )

                while not pending.event.wait(timeout=0.05):
                    if cancel.cancelled:
                        with app._lock:
                            app._pending.pop(approval_id, None)
                        app._publish({"kind": "approval_done", "id": approval_id, "allow": False})
                        return False

                with app._lock:
                    app._pending.pop(approval_id, None)
                allowed = bool(pending.decision)
                app._publish({"kind": "approval_done", "id": approval_id, "allow": allowed})
                return allowed

        return _WebSink(), _WebGate()

    def _run_task_worker(self, task: str, cancel: CancelToken) -> None:
        sink, gate = self._make_sink_and_gate(cancel)
        try:
            result = run_task(
                task,
                history=self._history,
                provider=self.provider,
                registry=self.registry,
                gate=gate,
                sink=sink,
                cancel=cancel,
                step_limit=self.settings.step_limit,
                checks=self.checks,
                dry_run=self.dry_run,
            )
            self._publish({"kind": "done", "stopped": result.stopped, "steps": result.steps})
        except ProviderError as exc:
            self._publish({"kind": "error", "text": str(exc)})
        except Exception:
            self._publish({"kind": "error", "text": "an internal error stopped the task"})
        finally:
            if self.browser is not None:
                self.browser.close()
            with self._lock:
                self._busy = False
                self._cancel = None
            self._publish({"kind": "status", "state": "idle"})

    def _run_google_signin_worker(self, cancel: CancelToken) -> None:
        try:
            self.google.sign_in(self._open_browser, cancel=cancel)
            self._publish({"kind": "google", "state": "signed_in"})
        except Exception as exc:
            if cancel.cancelled:
                self._publish({"kind": "google", "state": "cancelled"})
            elif isinstance(exc, GoogleError):
                self._publish({"kind": "google", "state": "error", "text": str(exc)})
            else:
                self._publish({"kind": "google", "state": "error", "text": "Google sign-in failed"})
        finally:
            with self._lock:
                self._google_waiting = False
                self._google_cancel = None

    def __call__(self, environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
        if not self._valid_host(environ):
            return self._respond_text(start_response, "403 Forbidden", "forbidden")

        method = str(environ.get("REQUEST_METHOD", "GET")).upper()
        path = str(environ.get("PATH_INFO", "/"))

        if method == "GET" and path in _STATIC_FILES:
            filename, ctype = _STATIC_FILES[path]
            content = (STATIC_DIR / filename).read_bytes()
            headers = self._security_headers(ctype)
            headers.append(("Content-Length", str(len(content))))
            start_response("200 OK", headers)
            return [content]

        if not path.startswith("/api/"):
            return self._respond_text(start_response, "404 Not Found", "not found")

        provided = str(environ.get("HTTP_X_MAXSE_TOKEN", ""))
        if not provided or not hmac.compare_digest(provided, self.token):
            return self._respond_json(start_response, "401 Unauthorized", {"error": "unauthorized"})

        if method == "GET" and path == "/api/status":
            with self._lock:
                payload = {
                    "provider": self.settings.provider,
                    "model": self.settings.model,
                    "cloud": self.settings.provider in {"anthropic", "openai-compatible"},
                    "busy": self._busy,
                    "desktop": self.desktop.enabled,
                    "messages": len(self._history),
                    "google": {
                        "configured": self.google.configured(),
                        "signed_in": self.google.signed_in(),
                        "waiting": self._google_waiting,
                    },
                }
            return self._respond_json(start_response, "200 OK", payload)

        if method == "GET" and path == "/api/events":
            qs = parse_qs(str(environ.get("QUERY_STRING", "")))
            raw_since = qs.get("since", ["0"])[0]
            try:
                since = max(0, int(raw_since))
            except ValueError:
                return self._respond_json(
                    start_response, "400 Bad Request", {"error": "since must be a whole number"}
                )
            with self._lock:
                events = list(self._events[since:])
            return self._respond_json(start_response, "200 OK", {"events": events})

        if method != "POST":
            return self._respond_json(
                start_response, "405 Method Not Allowed", {"error": "method not allowed"}
            )

        allow_empty = path in {
            "/api/stop",
            "/api/clear",
            "/api/google/signin",
            "/api/google/cancel",
            "/api/google/signout",
        }
        body, err = self._read_json_body(environ, allow_empty=allow_empty)
        if err is not None or body is None:
            return self._respond_json(
                start_response, "400 Bad Request", {"error": err or "bad request"}
            )

        if path == "/api/task":
            raw_task = body.get("task")
            if not isinstance(raw_task, str) or not raw_task.strip():
                return self._respond_json(
                    start_response, "400 Bad Request", {"error": "task must not be empty"}
                )
            task = raw_task.strip()
            with self._lock:
                if self._busy:
                    return self._respond_json(
                        start_response, "409 Conflict", {"error": "a task is already running"}
                    )
                self._busy = True
                cancel = CancelToken()
                self._cancel = cancel

            self._publish({"kind": "status", "state": "running"})
            thread = threading.Thread(
                target=self._run_task_worker,
                args=(task, cancel),
                daemon=True,
            )
            thread.start()
            return self._respond_json(start_response, "202 Accepted", {"ok": True})

        if path == "/api/approval":
            approval_id = body.get("id")
            allow = body.get("allow")
            if not isinstance(approval_id, str) or not isinstance(allow, bool):
                return self._respond_json(
                    start_response, "400 Bad Request", {"error": "id and allow are required"}
                )
            with self._lock:
                pending = self._pending.get(approval_id)
                if pending is None:
                    return self._respond_json(
                        start_response, "400 Bad Request", {"error": "unknown approval id"}
                    )
                pending.decision = allow
                pending.event.set()
            return self._respond_json(start_response, "200 OK", {"ok": True})

        if path == "/api/stop":
            self.stop()
            return self._respond_json(start_response, "200 OK", {"ok": True})

        if path == "/api/desktop":
            enabled = body.get("enabled")
            if not isinstance(enabled, bool):
                return self._respond_json(
                    start_response, "400 Bad Request", {"error": "enabled must be true or false"}
                )
            with self._lock:
                self.desktop.enabled = enabled
                sync_desktop_tools(self.registry, self.desktop)
                desktop_enabled = self.desktop.enabled
            return self._respond_json(start_response, "200 OK", {"desktop": desktop_enabled})

        if path == "/api/clear":
            with self._lock:
                if self._busy:
                    return self._respond_json(
                        start_response,
                        "409 Conflict",
                        {"error": "cannot clear while a task is running"},
                    )
                self._history.clear()
            self._publish({"kind": "cleared"})
            return self._respond_json(start_response, "200 OK", {"ok": True})

        if path == "/api/google/signin":
            if not self.google.configured():
                return self._respond_json(
                    start_response,
                    "400 Bad Request",
                    {"error": "set MAXSE_GOOGLE_CLIENT_ID to your Google OAuth client ID first"},
                )
            with self._lock:
                if self._google_waiting:
                    return self._respond_json(
                        start_response,
                        "409 Conflict",
                        {"error": "Google sign-in is already waiting"},
                    )
                self._google_waiting = True
                cancel = CancelToken()
                self._google_cancel = cancel

            self._publish({"kind": "google", "state": "waiting"})
            thread = threading.Thread(
                target=self._run_google_signin_worker,
                args=(cancel,),
                daemon=True,
            )
            thread.start()
            return self._respond_json(start_response, "202 Accepted", {"ok": True})

        if path == "/api/google/cancel":
            with self._lock:
                if self._google_cancel is not None:
                    self._google_cancel.cancel()
            return self._respond_json(start_response, "200 OK", {"ok": True})

        if path == "/api/google/signout":
            self.google.sign_out()
            self._publish({"kind": "google", "state": "signed_out"})
            return self._respond_json(start_response, "200 OK", {"ok": True})

        return self._respond_json(start_response, "404 Not Found", {"error": "unknown endpoint"})


class WebServer:
    """Manages a background WSGIServer bound to 127.0.0.1:0."""

    def __init__(self, app: WebApp) -> None:
        self.app = app
        self._httpd: WSGIServer = make_server(
            "127.0.0.1",
            0,
            app,
            handler_class=_QuietHandler,
        )
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return int(self._httpd.server_address[1])

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/#token={self.app.token}"

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> str:
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.url

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
