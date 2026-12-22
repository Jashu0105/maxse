"""Local Ollama provider."""

from __future__ import annotations

import json
from collections.abc import Callable, Generator, Sequence
from typing import Any

import httpx

from maxse.core.settings import DEFAULT_OLLAMA_URL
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
    "screen images can only be sent to a local Ollama server at 127.0.0.1 or ::1."
)

NOT_RUNNING = (
    "Ollama is not running at {url}. Install it from https://ollama.com "
    "(macOS: open the app after installing; Windows: run the installer), "
    "start it, and try again."
)


def _normalize_model_name(name: str) -> str:
    return name if ":" in name else f"{name}:latest"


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


def _messages_to_wire(messages: Sequence[Message]) -> list[dict[str, Any]]:
    wire: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "tool":
            item: dict[str, Any] = {
                "role": "tool",
                "content": msg.content,
                "tool_name": msg.tool_name,
            }
        elif msg.role == "assistant" and msg.tool_calls:
            item = {
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "function": {
                            "name": call.name,
                            "arguments": call.arguments,
                        }
                    }
                    for call in msg.tool_calls
                ],
            }
        else:
            item = {"role": msg.role, "content": msg.content}
        if msg.images:
            item["images"] = list(msg.images)
        wire.append(item)
    return wire


class OllamaProvider(Provider):
    """Connects to a local Ollama server over HTTP."""

    name = "ollama"

    def __init__(
        self,
        model: str,
        base_url: str = DEFAULT_OLLAMA_URL,
        *,
        confirm_pull: Callable[[str], bool] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._confirm_pull = confirm_pull
        self._client = client

    def _ensure_model(self, client: httpx.Client) -> None:
        try:
            resp = client.get(f"{self.base_url}/api/tags")
        except httpx.TransportError as exc:
            raise ProviderUnavailable(NOT_RUNNING.format(url=self.base_url)) from exc
        if resp.status_code >= 400:
            raise ProviderError(f"Ollama returned HTTP {resp.status_code}.")

        tags_data = parse_json(resp.text)
        raw_models = tags_data.get("models")
        installed: set[str] = set()
        if isinstance(raw_models, list):
            for entry in raw_models:
                if isinstance(entry, dict):
                    raw_name = entry.get("name") or entry.get("model")
                    if isinstance(raw_name, str) and raw_name:
                        installed.add(_normalize_model_name(raw_name))

        target = _normalize_model_name(self.model)
        if target in installed:
            return

        approved = self._confirm_pull(self.model) if self._confirm_pull is not None else False
        if not approved:
            raise ProviderError(
                f"the model '{self.model}' is not installed. Run: ollama pull {self.model}"
            )

        try:
            pull_resp = client.post(
                f"{self.base_url}/api/pull",
                json={"model": self.model, "stream": False},
                timeout=None,
            )
        except httpx.TransportError as exc:
            raise ProviderUnavailable(NOT_RUNNING.format(url=self.base_url)) from exc
        if pull_resp.status_code >= 400:
            raise ProviderError(f"Ollama returned HTTP {pull_resp.status_code}.")
        pull_data = parse_json(pull_resp.text)
        if pull_data.get("status") != "success":
            raise ProviderError(f"Ollama could not download '{self.model}'.")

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
        self._ensure_model(client)

        payload: dict[str, Any] = {
            "model": self.model,
            "stream": True,
            "messages": _messages_to_wire(messages),
        }
        if tools:
            payload["tools"] = _tools_to_wire(tools)

        call_index = 0
        try:
            with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                if resp.status_code >= 400:
                    raise ProviderError(f"Ollama returned HTTP {resp.status_code}.")
                for line in resp.iter_lines():
                    if not line.strip():
                        continue
                    data = parse_json(line)
                    if "error" in data and data["error"]:
                        raise ProviderError("Ollama could not complete the request.")
                    msg = data.get("message")
                    if not isinstance(msg, dict):
                        continue
                    content = msg.get("content")
                    if isinstance(content, str) and content:
                        yield TextDelta(content)
                    raw_calls = msg.get("tool_calls")
                    if isinstance(raw_calls, list):
                        for item in raw_calls:
                            if not isinstance(item, dict):
                                continue
                            fn = item.get("function")
                            if not isinstance(fn, dict):
                                continue
                            name = fn.get("name")
                            if not isinstance(name, str) or not name:
                                continue
                            raw_args = fn.get("arguments", {})
                            if isinstance(raw_args, str):
                                arguments = parse_json(raw_args) if raw_args.strip() else {}
                            elif isinstance(raw_args, dict):
                                arguments = raw_args
                            else:
                                raise ProviderError(
                                    "a model server sent a response Maxse could not read"
                                )
                            call_index += 1
                            yield ToolCallRequest(
                                ToolCall(
                                    id=f"ollama-{call_index}",
                                    name=name,
                                    arguments=arguments,
                                )
                            )
        except httpx.TransportError as exc:
            raise ProviderUnavailable(NOT_RUNNING.format(url=self.base_url)) from exc
        except json.JSONDecodeError as exc:
            raise ProviderError("a model server sent a response Maxse could not read") from exc
