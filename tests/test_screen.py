"""Offline tests for local-only vision support and in-memory screen capture."""

from __future__ import annotations

import base64
import builtins
import io
import json
import sys
import types
from collections.abc import Generator, Sequence
from typing import Any

import httpx
import pytest

from maxse.core.cancel import Cancelled, CancelToken
from maxse.core.settings import Settings
from maxse.models.anthropic import AnthropicProvider
from maxse.models.anthropic import to_wire as anthropic_to_wire
from maxse.models.base import (
    LOOPBACK_HOSTS,
    Event,
    Message,
    Provider,
    ProviderError,
    TextDelta,
    ToolSpec,
    is_loopback_url,
)
from maxse.models.ollama import OllamaProvider
from maxse.models.openai_compatible import OpenAICompatibleProvider
from maxse.models.openai_compatible import to_wire as openai_to_wire
from maxse.platform.common.system import SystemActionError
from maxse.safety.policy import ToolDenied
from maxse.tools.registry import ToolRegistry
from maxse.tools.screen import (
    DEFAULT_SCREEN_QUESTION,
    INSTALL_VISION_MESSAGE,
    SCREEN_DISABLED_MESSAGE,
    ScreenControl,
    capture_screen_png,
    is_loopback_provider,
    screen_tools,
    sync_screen_tools,
)


class _FakeVisionProvider(Provider):
    name = "fake-vision"

    def __init__(
        self,
        events: Sequence[Event],
        *,
        cancel_after_first: CancelToken | None = None,
        raise_error: Exception | None = None,
    ) -> None:
        self._events = list(events)
        self._cancel_after_first = cancel_after_first
        self._raise_error = raise_error
        self.seen_messages: list[list[Message]] = []
        self.seen_tools: list[list[ToolSpec]] = []

    def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Generator[Event, None, None]:
        self.seen_messages.append(list(messages))
        self.seen_tools.append(list(tools))
        if self._raise_error is not None:
            raise self._raise_error
        for idx, event in enumerate(self._events):
            yield event
            if idx == 0 and self._cancel_after_first is not None:
                self._cancel_after_first.cancel()


def _fail_if_called(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"unexpected HTTP request: {request.method} {request.url}")


def test_loopback_hosts_constant() -> None:
    assert frozenset({"127.0.0.1", "::1"}) == LOOPBACK_HOSTS


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434",
        "https://127.0.0.1:8443/v1",
        "http://[::1]:11434",
        "https://[::1]/v1",
        "  HTTP://127.0.0.1:8000/v1  ",
    ],
)
def test_is_loopback_url_accepts_loopback_http_and_https(url: str) -> None:
    assert is_loopback_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://127.0.0.2:11434",
        "http://0.0.0.0:11434",
        "https://api.openai.com/v1",
        "http://127.0.0.1.evil.example:11434",
        "http://127.0.0.1@evil.example:11434",
        "http://user:pass@127.0.0.1:11434",
        "http://evil.example\\@127.0.0.1:11434",
        "http://127.0.0.1:badport",
        "http://127.0.0.1:99999",
        "http://127.0.0.1:0",
        "http://127.0.0.1\n",
        "http://127.0.0.1\t:11434",
        "http://127.0.0.1\x00:11434",
        "ftp://127.0.0.1:11434",
        "file:///127.0.0.1",
        "http://[::1",
        "",
    ],
)
def test_is_loopback_url_rejects_non_loopback_and_non_http(url: str) -> None:
    assert is_loopback_url(url) is False


def test_settings_vision_model_from_env() -> None:
    assert Settings.from_env({}).vision_model is None
    assert Settings.from_env({"MAXSE_VISION_MODEL": "   "}).vision_model is None
    assert Settings.from_env({"MAXSE_VISION_MODEL": "llava:7b"}).vision_model == "llava:7b"


def test_is_loopback_provider() -> None:
    assert is_loopback_provider(Settings(provider="ollama", ollama_url="http://127.0.0.1:11434"))
    assert is_loopback_provider(Settings(provider="ollama", ollama_url="http://[::1]:11434"))
    assert not is_loopback_provider(
        Settings(provider="ollama", ollama_url="http://localhost:11434")
    )
    assert not is_loopback_provider(
        Settings(provider="ollama", ollama_url="https://ollama.example.com")
    )
    assert is_loopback_provider(
        Settings(provider="openai-compatible", openai_base_url="http://127.0.0.1:8000/v1")
    )
    assert not is_loopback_provider(
        Settings(provider="openai-compatible", openai_base_url="https://api.example.com/v1")
    )
    assert not is_loopback_provider(Settings(provider="openai-compatible", openai_base_url=None))
    assert not is_loopback_provider(Settings(provider="anthropic"))


def test_ollama_refuses_images_on_non_loopback_url_without_network() -> None:
    client = httpx.Client(transport=httpx.MockTransport(_fail_if_called))
    provider = OllamaProvider(
        model="llava:7b",
        base_url="https://remote.example.com",
        client=client,
    )
    with pytest.raises(ProviderError, match=r"127\.0\.0\.1 or ::1"):
        list(provider.stream([Message(role="user", content="look", images=("aGVsbG8=",))], ()))


def test_ollama_sends_images_field_on_loopback_and_omits_when_empty() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llava:7b"}]})
        if request.url.path == "/api/chat":
            captured.append(json.loads(request.content.decode()))
            return httpx.Response(200, text=json.dumps({"message": {"content": "A desktop"}}))
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OllamaProvider(model="llava:7b", base_url="http://[::1]:11434", client=client)
    events = list(
        provider.stream(
            [
                Message(role="user", content="plain"),
                Message(role="user", content="look", images=("aGVsbG8=",)),
            ],
            (),
        )
    )
    assert events == [TextDelta("A desktop")]
    sent = captured[0]["messages"]
    assert "images" not in sent[0]
    assert sent[1]["images"] == ["aGVsbG8="]


def test_openai_compatible_refuses_images_on_non_loopback_without_network() -> None:
    client = httpx.Client(transport=httpx.MockTransport(_fail_if_called))
    provider = OpenAICompatibleProvider(
        base_url="https://api.example.com/v1",
        model="vision",
        client=client,
    )
    with pytest.raises(ProviderError, match=r"127\.0\.0\.1 or ::1"):
        list(provider.stream([Message(role="user", content="look", images=("aGVsbG8=",))], ()))


def test_openai_compatible_formats_image_url_blocks_on_loopback() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode()))
        chunk = {"choices": [{"delta": {"content": "Editor window"}}]}
        return httpx.Response(200, text=f"data: {json.dumps(chunk)}\ndata: [DONE]\n")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        base_url="http://127.0.0.1:8000/v1",
        model="local-vlm",
        client=client,
    )
    events = list(
        provider.stream(
            [
                Message(role="user", content="text only"),
                Message(role="user", content="What is this?", images=("aGVsbG8=",)),
                Message(role="user", content="", images=("d29ybGQ=",)),
            ],
            (),
        )
    )
    assert events == [TextDelta("Editor window")]
    sent = captured[0]["messages"]
    assert sent[0] == {"role": "user", "content": "text only"}
    assert sent[1] == {
        "role": "user",
        "content": [
            {"type": "text", "text": "What is this?"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,aGVsbG8="}},
        ],
    }
    assert sent[2] == {
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,d29ybGQ="}},
        ],
    }
    assert openai_to_wire([Message(role="user", content="hi")]) == [
        {"role": "user", "content": "hi"}
    ]


def test_anthropic_refuses_images_without_network() -> None:
    client = httpx.Client(transport=httpx.MockTransport(_fail_if_called))
    provider = AnthropicProvider(api_key="k", client=client)
    with pytest.raises(ProviderError, match="Anthropic"):
        list(provider.stream([Message(role="user", content="look", images=("aGVsbG8=",))], ()))
    with pytest.raises(ProviderError, match="Anthropic"):
        anthropic_to_wire([Message(role="user", content="look", images=("aGVsbG8=",))])


def test_screen_control_refuses_when_disabled_and_uses_capturer_when_allowed() -> None:
    calls = 0

    def fake_capture() -> bytes:
        nonlocal calls
        calls += 1
        return b"png-bytes"

    control = ScreenControl(allowed=False, capturer=fake_capture)
    with pytest.raises(ToolDenied) as exc_info:
        control.capture()
    assert str(exc_info.value) == SCREEN_DISABLED_MESSAGE
    assert calls == 0

    control.allowed = True
    assert control.capture() == b"png-bytes"
    assert calls == 1


def test_capture_screen_png_missing_pillow_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "PIL", raising=False)
    monkeypatch.delitem(sys.modules, "PIL.ImageGrab", raising=False)
    real_import = builtins.__import__

    def fake_import(
        name: str,
        globals: dict[str, object] | None = None,
        locals: dict[str, object] | None = None,
        fromlist: tuple[str, ...] = (),
        level: int = 0,
    ) -> object:
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("no pillow")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(SystemActionError) as exc_info:
        capture_screen_png()
    assert str(exc_info.value) == INSTALL_VISION_MESSAGE


def test_capture_screen_png_encodes_in_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    closed = False

    class _FakeImage:
        def save(self, buffer: io.BytesIO, *, format: str) -> None:
            assert format == "PNG"
            buffer.write(b"\x89PNGfake")

        def close(self) -> None:
            nonlocal closed
            closed = True

    fake_grab = types.ModuleType("PIL.ImageGrab")
    fake_grab.grab = lambda: _FakeImage()  # type: ignore[attr-defined]
    fake_pil = types.ModuleType("PIL")
    fake_pil.ImageGrab = fake_grab  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "PIL", fake_pil)
    monkeypatch.setitem(sys.modules, "PIL.ImageGrab", fake_grab)

    assert capture_screen_png() == b"\x89PNGfake"
    assert closed is True


def test_describe_screen_success_and_never_returns_base64() -> None:
    raw_png = b"\x89PNG\r\n\x1a\nfake-image"
    b64 = base64.b64encode(raw_png).decode("ascii")
    provider = _FakeVisionProvider([TextDelta("Terminal "), TextDelta(f"showing {b64}")])
    screen = ScreenControl(allowed=True, capturer=lambda: raw_png)
    reg = ToolRegistry()
    for item in screen_tools(screen, lambda: provider):
        reg.register(item)

    tool = reg.get("describe_screen")
    assert tool is not None
    assert tool.risk == "read"
    assert tool.sensitive is True
    assert reg.argument_error(tool, {}) is None
    assert reg.argument_error(tool, {"question": "What app is open?"}) is None

    output = reg.run(tool, {"question": "What app is open?"}, CancelToken())
    assert output == "Terminal showing [image omitted]"
    assert b64 not in output
    assert provider.seen_tools == [[]]
    assert provider.seen_messages == [
        [Message(role="user", content="What app is open?", images=(b64,))]
    ]

    default_provider = _FakeVisionProvider([TextDelta("Desktop")])
    default_reg = ToolRegistry()
    for item in screen_tools(screen, lambda: default_provider):
        default_reg.register(item)
    default_tool = default_reg.get("describe_screen")
    assert default_tool is not None
    assert default_reg.run(default_tool, {}, CancelToken()) == "Desktop"
    assert default_provider.seen_messages[0][0].content == DEFAULT_SCREEN_QUESTION


def test_describe_screen_denied_and_missing_pillow_and_provider_error() -> None:
    factory_calls = 0

    def factory() -> Provider:
        nonlocal factory_calls
        factory_calls += 1
        return _FakeVisionProvider([TextDelta("unused")])

    disabled = ScreenControl(allowed=False, capturer=lambda: b"x")
    reg = ToolRegistry()
    for tool in screen_tools(disabled, factory):
        reg.register(tool)
    tool_obj = reg.get("describe_screen")
    assert tool_obj is not None
    assert reg.run(tool_obj, {}, CancelToken()) == f"denied: {SCREEN_DISABLED_MESSAGE}"
    assert factory_calls == 0

    def missing_pillow() -> bytes:
        raise SystemActionError(INSTALL_VISION_MESSAGE)

    missing_reg = ToolRegistry()
    for tool in screen_tools(ScreenControl(allowed=True, capturer=missing_pillow), factory):
        missing_reg.register(tool)
    missing_tool = missing_reg.get("describe_screen")
    assert missing_tool is not None
    assert missing_reg.run(missing_tool, {}, CancelToken()) == f"error: {INSTALL_VISION_MESSAGE}"

    failing_provider = _FakeVisionProvider([], raise_error=ProviderError("vision model missing"))
    err_reg = ToolRegistry()
    err_screen = ScreenControl(allowed=True, capturer=lambda: b"x")
    for tool in screen_tools(err_screen, lambda: failing_provider):
        err_reg.register(tool)
    err_tool = err_reg.get("describe_screen")
    assert err_tool is not None
    assert err_reg.run(err_tool, {}, CancelToken()) == "error: vision model missing"


def test_describe_screen_cancel_handling() -> None:
    captured = False

    def fake_capture() -> bytes:
        nonlocal captured
        captured = True
        return b"png"

    screen = ScreenControl(allowed=True, capturer=fake_capture)
    provider = _FakeVisionProvider([TextDelta("hello")])
    reg = ToolRegistry()
    for tool in screen_tools(screen, lambda: provider):
        reg.register(tool)
    tool_obj = reg.get("describe_screen")
    assert tool_obj is not None

    pre_cancelled = CancelToken()
    pre_cancelled.cancel()
    with pytest.raises(Cancelled):
        reg.run(tool_obj, {}, pre_cancelled)
    assert captured is False

    mid_cancel = CancelToken()
    stream_provider = _FakeVisionProvider(
        [TextDelta("part1"), TextDelta("part2")],
        cancel_after_first=mid_cancel,
    )
    mid_reg = ToolRegistry()
    for tool in screen_tools(screen, lambda: stream_provider):
        mid_reg.register(tool)
    mid_tool = mid_reg.get("describe_screen")
    assert mid_tool is not None
    with pytest.raises(Cancelled):
        mid_reg.run(mid_tool, {}, mid_cancel)


def test_sync_screen_tools_registers_and_unregisters_idempotently() -> None:
    screen = ScreenControl(allowed=False, capturer=lambda: b"png")
    reg = ToolRegistry()

    def factory() -> Provider:
        return _FakeVisionProvider([TextDelta("ok")])

    sync_screen_tools(reg, screen, factory)
    assert reg.get("describe_screen") is None
    sync_screen_tools(reg, screen, factory)
    assert reg.get("describe_screen") is None

    screen.allowed = True
    sync_screen_tools(reg, screen, factory)
    assert reg.get("describe_screen") is not None
    sync_screen_tools(reg, screen, factory)
    assert reg.get("describe_screen") is not None

    screen.allowed = False
    sync_screen_tools(reg, screen, factory)
    assert reg.get("describe_screen") is None
