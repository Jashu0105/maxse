"""Base types and interfaces for model providers."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Generator, Sequence
from dataclasses import dataclass
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]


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
