"""Tests for Ollama, Anthropic, OpenAI-compatible providers, and build_provider."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from maxse.core.settings import DEFAULT_OLLAMA_URL, Settings
from maxse.models.anthropic import AnthropicProvider
from maxse.models.anthropic import to_wire as anthropic_to_wire
from maxse.models.base import (
    Message,
    ProviderError,
    ProviderUnavailable,
    TextDelta,
    ToolCall,
    ToolCallRequest,
    ToolSpec,
)
from maxse.models.factory import build_provider
from maxse.models.ollama import NOT_RUNNING, OllamaProvider
from maxse.models.openai_compatible import OpenAICompatibleProvider

_TOOLS = [
    ToolSpec(
        name="echo",
        description="Echo.",
        parameters={"type": "object", "properties": {"text": {"type": "string"}}},
    )
]


def test_ollama_streams_text_and_tool_calls() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llama3.2:3b"}]})
        if request.url.path == "/api/chat":
            ndjson = "\n".join(
                [
                    json.dumps({"message": {"content": "Checking..."}}),
                    json.dumps(
                        {
                            "message": {
                                "content": "",
                                "tool_calls": [
                                    {"function": {"name": "echo", "arguments": {"text": "hi"}}}
                                ],
                            }
                        }
                    ),
                ]
            )
            return httpx.Response(200, text=ndjson)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OllamaProvider(model="llama3.2:3b", client=client)
    events = list(provider.stream([Message(role="user", content="hi")], _TOOLS))
    assert events == [
        TextDelta("Checking..."),
        ToolCallRequest(ToolCall(id="ollama-1", name="echo", arguments={"text": "hi"})),
    ]


def test_unreachable_ollama_gives_clear_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OllamaProvider(model="llama3.2:3b", base_url="http://127.0.0.1:9", client=client)
    with pytest.raises(ProviderUnavailable) as exc_info:
        list(provider.stream([Message(role="user", content="hi")], ()))
    assert str(exc_info.value) == NOT_RUNNING.format(url="http://127.0.0.1:9")


def test_ollama_declined_and_confirmed_pull() -> None:
    pulled: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            models = [{"name": m} for m in pulled]
            return httpx.Response(200, json={"models": models})
        if request.url.path == "/api/pull":
            body = json.loads(request.content.decode())
            pulled.append(body["model"])
            return httpx.Response(200, json={"status": "success"})
        if request.url.path == "/api/chat":
            return httpx.Response(200, text=json.dumps({"message": {"content": "ready"}}))
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    declined = OllamaProvider(model="qwen2.5:3b", confirm_pull=lambda _m: False, client=client)
    with pytest.raises(ProviderError, match="ollama pull qwen2.5:3b"):
        list(declined.stream([Message(role="user", content="hi")], ()))

    confirmed = OllamaProvider(model="qwen2.5:3b", confirm_pull=lambda _m: True, client=client)
    events = list(confirmed.stream([Message(role="user", content="hi")], ()))
    assert events == [TextDelta("ready")]
    assert pulled == ["qwen2.5:3b"]


def test_anthropic_streams_text_and_tool_use_and_401() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("x-api-key") == "bad":
            return httpx.Response(401, json={"error": {"type": "authentication_error"}})
        events_list = [
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "Hi "},
            },
            {"type": "content_block_stop", "index": 0},
            {
                "type": "content_block_start",
                "index": 1,
                "content_block": {"type": "tool_use", "id": "tu_1", "name": "echo"},
            },
            {
                "type": "content_block_delta",
                "index": 1,
                "delta": {"type": "input_json_delta", "partial_json": '{"text":'},
            },
            {
                "type": "content_block_delta",
                "index": 1,
                "delta": {"type": "input_json_delta", "partial_json": '"yo"}'},
            },
            {"type": "content_block_stop", "index": 1},
        ]
        sse = "\n".join(f"data: {json.dumps(ev)}" for ev in events_list)
        return httpx.Response(200, text=sse)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = AnthropicProvider(api_key="good", client=client)
    events = list(provider.stream([Message(role="user", content="hi")], _TOOLS))
    assert events == [
        TextDelta("Hi "),
        ToolCallRequest(ToolCall(id="tu_1", name="echo", arguments={"text": "yo"})),
    ]

    bad = AnthropicProvider(api_key="bad", client=client)
    with pytest.raises(ProviderError, match="rejected the API key"):
        list(bad.stream([Message(role="user", content="hi")], _TOOLS))


def test_anthropic_message_translation() -> None:
    system, wire = anthropic_to_wire(
        [
            Message(role="system", content="sys1"),
            Message(role="system", content="sys2"),
            Message(role="user", content="hello"),
            Message(
                role="assistant",
                content="calling",
                tool_calls=(ToolCall(id="t1", name="echo", arguments={"text": "x"}),),
            ),
            Message(role="tool", content="r1", tool_call_id="t1", tool_name="echo"),
            Message(role="tool", content="r2", tool_call_id="t2", tool_name="echo"),
        ]
    )
    assert system == "sys1\n\nsys2"
    assert wire[0] == {"role": "user", "content": "hello"}
    assert wire[1]["role"] == "assistant"
    assert wire[1]["content"][1] == {
        "type": "tool_use",
        "id": "t1",
        "name": "echo",
        "input": {"text": "x"},
    }
    assert wire[2] == {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "r1"},
            {"type": "tool_result", "tool_use_id": "t2", "content": "r2"},
        ],
    }


def test_openai_compatible_streams_text_and_json_string_tool_args() -> None:
    captured_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(json.loads(request.content.decode()))
        c1 = {"choices": [{"delta": {"content": "Working"}}]}
        c2 = {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "c1",
                                "function": {"name": "echo", "arguments": '{"text": '},
                            }
                        ]
                    }
                }
            ]
        }
        c3 = {
            "choices": [
                {"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"ok"}'}}]}}
            ]
        }
        sse = "\n".join([f"data: {json.dumps(c)}" for c in (c1, c2, c3)] + ["data: [DONE]"])
        return httpx.Response(200, text=sse)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        base_url="http://127.0.0.1:8000/v1",
        model="local",
        api_key="k",
        client=client,
    )
    msgs = [
        Message(
            role="assistant",
            content="",
            tool_calls=(ToolCall(id="old", name="echo", arguments={"text": "1"}),),
        ),
        Message(role="tool", content="echo: 1", tool_call_id="old", tool_name="echo"),
    ]
    events = list(provider.stream(msgs, _TOOLS))
    assert events == [
        TextDelta("Working"),
        ToolCallRequest(ToolCall(id="c1", name="echo", arguments={"text": "ok"})),
    ]
    sent_args = captured_bodies[0]["messages"][0]["tool_calls"][0]["function"]["arguments"]
    assert isinstance(sent_args, str)
    assert json.loads(sent_args) == {"text": "1"}


def test_factory_builds_providers_and_prompts_once_for_anthropic() -> None:
    ollama = build_provider(Settings())
    assert isinstance(ollama, OllamaProvider)
    assert ollama.base_url == DEFAULT_OLLAMA_URL

    anth_env = build_provider(
        Settings.from_env({"MAXSE_PROVIDER": "anthropic"}),
        environ={"ANTHROPIC_API_KEY": "env-key"},
    )
    assert isinstance(anth_env, AnthropicProvider)

    prompts: list[str] = []

    def _ask(prompt: str) -> str:
        prompts.append(prompt)
        return "typed-key"

    anth_prompt = build_provider(
        Settings.from_env({"MAXSE_PROVIDER": "anthropic"}),
        environ={},
        ask_secret=_ask,
    )
    assert isinstance(anth_prompt, AnthropicProvider)
    assert len(prompts) == 1
