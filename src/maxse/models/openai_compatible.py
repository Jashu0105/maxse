"""OpenAI-compatible chat completions provider."""

from __future__ import annotations

import json
from collections.abc import Generator, Sequence
from typing import Any

import httpx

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
    is_loopback_url,
    parse_json,
)

IMAGES_NON_LOOPBACK_ERROR = (
    "screen images can only be sent to a local OpenAI-compatible server at 127.0.0.1 or ::1."
)


def to_wire(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Translate Maxse messages into OpenAI chat completions messages."""
    wire: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "tool":
            wire.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id,
                    "content": msg.content,
                }
            )
        elif msg.role == "assistant" and msg.tool_calls:
            wire.append(
                {
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments),
                            },
                        }
                        for call in msg.tool_calls
                    ],
                }
            )
        elif msg.images:
            content: list[dict[str, Any]] = []
            if msg.content:
                content.append({"type": "text", "text": msg.content})
            for image in msg.images:
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image}"},
                    }
                )
            wire.append({"role": msg.role, "content": content})
        else:
            wire.append({"role": msg.role, "content": msg.content})
    return wire


def _tools_to_wire(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools
    ]


class OpenAICompatibleProvider(Provider):
    """Connects to any OpenAI-compatible chat completions server."""

    name = "openai-compatible"

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key or None
        self._client = client

    def __repr__(self) -> str:
        return f"OpenAICompatibleProvider(base_url={self.base_url!r}, model={self.model!r})"

    def _check_images_allowed(self, messages: Sequence[Message]) -> None:
        if any(msg.images for msg in messages) and not is_loopback_url(self.base_url):
            raise ProviderError(IMAGES_NON_LOOPBACK_ERROR)

    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Generator[Event, None, None]:
        self._check_images_allowed(messages)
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
        self._check_images_allowed(messages)
        headers: dict[str, str] = {"content-type": "application/json"}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"

        body: dict[str, Any] = {
            "model": self.model,
            "stream": True,
            "messages": to_wire(messages),
        }
        if tools:
            body["tools"] = _tools_to_wire(tools)

        fragments: dict[int, dict[str, Any]] = {}
        endpoint = f"{self.base_url}/chat/completions"

        try:
            with client.stream("POST", endpoint, headers=headers, json=body) as resp:
                if resp.status_code == 401:
                    raise ProviderError("The model server rejected the API key.")
                if resp.status_code >= 400:
                    raise ProviderError(f"The model server returned HTTP {resp.status_code}.")

                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw:
                        continue
                    if raw == "[DONE]":
                        break
                    payload = parse_json(raw)
                    choices = payload.get("choices")
                    if not isinstance(choices, list) or not choices:
                        continue
                    choice0 = choices[0]
                    if not isinstance(choice0, dict):
                        continue
                    delta = choice0.get("delta")
                    if not isinstance(delta, dict):
                        continue

                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        yield TextDelta(content)

                    raw_calls = delta.get("tool_calls")
                    if isinstance(raw_calls, list):
                        for item in raw_calls:
                            if not isinstance(item, dict):
                                continue
                            idx = int(item.get("index", 0))
                            entry = fragments.setdefault(
                                idx,
                                {"id": "", "name": "", "args": []},
                            )
                            cid = item.get("id")
                            if isinstance(cid, str) and cid:
                                entry["id"] = cid
                            fn = item.get("function")
                            if isinstance(fn, dict):
                                fname = fn.get("name")
                                if isinstance(fname, str) and fname:
                                    entry["name"] += fname
                                fargs = fn.get("arguments")
                                if isinstance(fargs, str) and fargs:
                                    entry["args"].append(fargs)
        except httpx.TransportError as exc:
            raise ProviderUnavailable(
                f"Could not reach the model server at {self.base_url}."
            ) from exc

        for idx in sorted(fragments):
            entry = fragments[idx]
            raw_args = "".join(entry["args"]).strip()
            arguments = parse_json(raw_args) if raw_args else {}
            call_id = entry["id"] or f"openai-{idx + 1}"
            yield ToolCallRequest(ToolCall(id=call_id, name=entry["name"], arguments=arguments))
