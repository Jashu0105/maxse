"""Anthropic Messages API provider (used only when explicitly selected)."""

from __future__ import annotations

from collections.abc import Generator, Sequence
from typing import Any

import httpx

from maxse.core.settings import DEFAULT_ANTHROPIC_MODEL
from maxse.models.base import (
    Event,
    Message,
    Provider,
    ProviderError,
    ProviderUnavailable,
    TextDelta,
    ToolCall,
    ToolCallRequest,
    ToolSpec,
    parse_json,
)

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
IMAGES_FORBIDDEN_ERROR = (
    "screen images cannot be sent to Anthropic; use a local loopback model server."
)


def to_wire(messages: Sequence[Message]) -> tuple[str, list[dict[str, Any]]]:
    """Translate Maxse messages into Anthropic system text and message list."""
    if any(msg.images for msg in messages):
        raise ProviderError(IMAGES_FORBIDDEN_ERROR)
    system_parts = [m.content for m in messages if m.role == "system" and m.content]
    system_text = "\n\n".join(system_parts)

    wire: list[dict[str, Any]] = []
    pending_tool_results: list[dict[str, Any]] = []

    def flush_tools() -> None:
        if pending_tool_results:
            wire.append({"role": "user", "content": list(pending_tool_results)})
            pending_tool_results.clear()

    for msg in messages:
        if msg.role == "system":
            continue
        if msg.role == "tool":
            pending_tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": msg.tool_call_id,
                    "content": msg.content,
                }
            )
            continue

        flush_tools()
        if msg.role == "assistant" and msg.tool_calls:
            blocks: list[dict[str, Any]] = []
            if msg.content:
                blocks.append({"type": "text", "text": msg.content})
            for call in msg.tool_calls:
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call.id,
                        "name": call.name,
                        "input": call.arguments,
                    }
                )
            wire.append({"role": "assistant", "content": blocks})
        else:
            wire.append({"role": msg.role, "content": msg.content})

    flush_tools()
    return system_text, wire


def _tools_to_wire(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "input_schema": tool.parameters,
        }
        for tool in tools
    ]


class AnthropicProvider(Provider):
    """Streams responses from Anthropic's Messages API."""

    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_ANTHROPIC_MODEL,
        *,
        endpoint: str = ANTHROPIC_URL,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self._endpoint = endpoint
        self._client = client

    def __repr__(self) -> str:
        return f"AnthropicProvider(model={self.model!r})"

    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Generator[Event, None, None]:
        if any(msg.images for msg in messages):
            raise ProviderError(IMAGES_FORBIDDEN_ERROR)
        if self._client is not None:
            yield from self._stream_with_client(self._client, messages, tools)
            return

        with httpx.Client(timeout=httpx.Timeout(30.0, read=300.0)) as client:
            yield from self._stream_with_client(client, messages, tools)

    def _stream_with_client(
        self,
        client: httpx.Client,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Generator[Event, None, None]:
        if any(msg.images for msg in messages):
            raise ProviderError(IMAGES_FORBIDDEN_ERROR)
        system_text, wire_messages = to_wire(messages)
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 4096,
            "stream": True,
            "messages": wire_messages,
        }
        if system_text:
            body["system"] = system_text
        if tools:
            body["tools"] = _tools_to_wire(tools)

        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

        active_tools: dict[int, tuple[str, str, list[str]]] = {}
        try:
            with client.stream("POST", self._endpoint, headers=headers, json=body) as resp:
                if resp.status_code == 401:
                    raise ProviderError("Anthropic rejected the API key.")
                if resp.status_code >= 400:
                    raise ProviderError(f"Anthropic returned HTTP {resp.status_code}.")

                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    payload = parse_json(raw)
                    event_type = payload.get("type")

                    if event_type == "content_block_start":
                        idx = int(payload.get("index", 0))
                        block = payload.get("content_block")
                        if isinstance(block, dict):
                            btype = block.get("type")
                            if btype == "tool_use":
                                cid = str(block.get("id", ""))
                                cname = str(block.get("name", ""))
                                active_tools[idx] = (cid, cname, [])
                            elif btype == "text":
                                text = block.get("text")
                                if isinstance(text, str) and text:
                                    yield TextDelta(text)

                    elif event_type == "content_block_delta":
                        idx = int(payload.get("index", 0))
                        delta = payload.get("delta")
                        if isinstance(delta, dict):
                            dtype = delta.get("type")
                            if dtype == "text_delta":
                                text = delta.get("text")
                                if isinstance(text, str) and text:
                                    yield TextDelta(text)
                            elif dtype == "input_json_delta" and idx in active_tools:
                                partial = delta.get("partial_json")
                                if isinstance(partial, str):
                                    active_tools[idx][2].append(partial)

                    elif event_type == "content_block_stop":
                        idx = int(payload.get("index", 0))
                        if idx in active_tools:
                            cid, cname, chunks = active_tools.pop(idx)
                            joined = "".join(chunks).strip()
                            args = parse_json(joined) if joined else {}
                            yield ToolCallRequest(ToolCall(id=cid, name=cname, arguments=args))

                    elif event_type == "error":
                        raise ProviderError("Anthropic reported an error while streaming.")

        except httpx.TransportError as exc:
            raise ProviderUnavailable("Could not reach Anthropic.") from exc
