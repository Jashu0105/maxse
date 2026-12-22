"""Base types and interfaces for model providers."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Generator, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlparse

Role = Literal["system", "user", "assistant", "tool"]
LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "::1"})


def is_loopback_url(url: str) -> bool:
    """Return True only for http/https URLs targeting 127.0.0.1 or ::1."""
    if "\\" in url or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        return False
    stripped = url.strip()
    if not stripped:
        return False
    try:
        parsed = urlparse(stripped)
        port = parsed.port
    except ValueError:
        return False
    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return False
    if port is not None and not 1 <= port <= 65535:
        return False
    return parsed.hostname in LOOPBACK_HOSTS


@dataclass(frozen=True)
class ToolSpec:
    """JSON-schema description of a tool exposed to a model."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    """A single tool invocation requested by a model."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Message:
    """One message in an in-memory conversation."""

    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str = ""
    tool_name: str = ""
    images: tuple[str, ...] = ()


@dataclass(frozen=True)
class TextDelta:
    """Incremental text streamed from a model."""

    text: str


@dataclass(frozen=True)
class ToolCallRequest:
    """A completed tool call emitted by a model."""

    call: ToolCall


Event = TextDelta | ToolCallRequest


class ProviderError(Exception):
    """A provider failure with a message safe to display to the user."""


class ProviderUnavailable(ProviderError):
    """The configured model server could not be reached."""


def parse_json(data: str | bytes) -> dict[str, Any]:
    """Parse a JSON object, raising ProviderError on invalid or non-object payloads."""
    try:
        parsed = json.loads(data)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ProviderError("a model server sent a response Maxse could not read") from exc
    if not isinstance(parsed, dict):
        raise ProviderError("a model server sent a response Maxse could not read")
    return parsed


def error_name(exc: BaseException) -> str:
    """Return the exception class name taken from repr(exc), never its message."""
    return repr(exc).split("(", 1)[0]


class Provider(ABC):
    """Abstract streaming model provider."""

    name: str

    @abstractmethod
    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Generator[Event, None, None]:
        """Stream text deltas and tool call requests for one model turn."""
