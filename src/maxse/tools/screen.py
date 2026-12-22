"""Local-only, in-memory screen capture and vision description tool."""

from __future__ import annotations

import base64
import importlib
import io
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from maxse.core.cancel import CancelToken
from maxse.core.settings import Settings
from maxse.models.base import (
    Message,
    Provider,
    ProviderError,
    TextDelta,
    is_loopback_url,
)
from maxse.platform.common.system import SystemActionError
from maxse.safety.policy import ToolDenied
from maxse.tools.registry import Tool, ToolRegistry
from maxse.tools.system import as_handler

SCREEN_DISABLED_MESSAGE = (
    "screen vision is off. It requires a local loopback model server "
    "(127.0.0.1 or ::1) and explicit screen-vision opt-in."
)
INSTALL_VISION_MESSAGE = "screen capture needs Pillow. Install it with: pip install 'maxse[vision]'"
DEFAULT_SCREEN_QUESTION = "Describe what is currently visible on the screen."


def is_loopback_provider(settings: Settings) -> bool:
    """Return True only when settings target a loopback Ollama or OpenAI-compatible server."""
    if settings.provider == "ollama":
        return is_loopback_url(settings.ollama_url)
    if settings.provider == "openai-compatible":
        return settings.openai_base_url is not None and is_loopback_url(settings.openai_base_url)
    return False


def capture_screen_png() -> bytes:
    """Capture the current screen into an in-memory PNG byte string with no temp files."""
    try:
        image_grab = importlib.import_module("PIL.ImageGrab")
    except ImportError as exc:
        raise SystemActionError(INSTALL_VISION_MESSAGE) from exc

    buffer = io.BytesIO()
    image: Any = None
    try:
        image = image_grab.grab()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    except OSError as exc:
        raise SystemActionError(
            "could not capture the screen. Check Screen Recording permission on macOS."
        ) from exc
    finally:
        buffer.close()
        close = getattr(image, "close", None)
        if callable(close):
            close()


@dataclass
class ScreenControl:
    """Gate and optional capture override for local-only screen vision."""

    allowed: bool = False
    capturer: Callable[[], bytes] | None = None

    def capture(self) -> bytes:
        if not self.allowed:
            raise ToolDenied(SCREEN_DISABLED_MESSAGE)
        capture_fn = capture_screen_png if self.capturer is None else self.capturer
        return capture_fn()


def screen_tools(
    screen: ScreenControl,
    vision_provider_factory: Callable[[], Provider],
) -> list[Tool]:
    """Create the local-only describe_screen tool."""

    def describe_screen(args: dict[str, Any], cancel: CancelToken) -> str:
        cancel.check()
        raw_question = args.get("question")
        question = (
            raw_question.strip()
            if isinstance(raw_question, str) and raw_question.strip()
            else DEFAULT_SCREEN_QUESTION
        )
        png: bytes | None = None
        b64: str | None = None
        msg: Message | None = None
        try:
            png = screen.capture()
            cancel.check()
            b64 = base64.b64encode(png).decode("ascii")
            msg = Message(role="user", content=question, images=(b64,))
            provider = vision_provider_factory()
            parts: list[str] = []
            for event in provider.stream([msg], ()):
                cancel.check()
                if isinstance(event, TextDelta):
                    parts.append(event.text)
            answer = "".join(parts).strip()
            if b64 and b64 in answer:
                answer = answer.replace(b64, "[image omitted]")
            return answer or "(no description returned)"
        except ProviderError as exc:
            return f"error: {exc}"
        finally:
            del msg
            del b64
            del png

    return [
        Tool(
            name="describe_screen",
            description=(
                "Capture the current screen in memory and describe it with a local vision model."
            ),
            parameters={
                "type": "object",
                "properties": {"question": {"type": "string"}},
                "additionalProperties": False,
            },
            risk="read",
            sensitive=True,
            handler=as_handler(describe_screen),
        )
    ]


def sync_screen_tools(
    registry: ToolRegistry,
    screen: ScreenControl,
    vision_provider_factory: Callable[[], Provider],
) -> None:
    """Register or unregister screen tools to match screen.allowed."""
    tools = screen_tools(screen, vision_provider_factory)
    if screen.allowed:
        for tool in tools:
            if registry.get(tool.name) is None:
                registry.register(tool)
    else:
        for tool in tools:
            if registry.get(tool.name) is not None:
                registry.unregister(tool.name)
