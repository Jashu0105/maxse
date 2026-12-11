"""Top-level scripted agent session run by the privacy test."""

from __future__ import annotations

from maxse.core.agent import NullSink, run_task
from maxse.core.cancel import CancelToken
from maxse.models.base import Message, TextDelta, ToolCall, ToolCallRequest
from maxse.models.mock import MockProvider
from maxse.safety.approval import Gate
from maxse.tools.registry import Tool, ToolRegistry


class _AllowGate(Gate):
    def approve(self, action: object) -> bool:
        return True


def _echo(args: dict[str, object], _cancel: CancelToken) -> str:
    return f"echo:{args['text']}"


registry = ToolRegistry()
registry.register(
    Tool(
        name="echo",
        description="Echo text.",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        risk="read",
        handler=_echo,
    )
)

provider = MockProvider(
    script=[
        [ToolCallRequest(ToolCall(id="1", name="echo", arguments={"text": "ping"}))],
        [TextDelta("all clear")],
    ]
)
history: list[Message] = []
result = run_task(
    "echo ping",
    history=history,
    provider=provider,
    registry=registry,
    gate=_AllowGate(),
    sink=NullSink(),
    cancel=CancelToken(),
    step_limit=5,
)
print(f"done: {result.stopped}")
