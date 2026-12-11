"""End-to-end agent, registry, and approval integration tests."""

from __future__ import annotations

from maxse.core.agent import run_task
from maxse.core.cancel import CancelToken
from maxse.models.base import Message, TextDelta, ToolCall, ToolCallRequest
from maxse.models.mock import MockProvider
from maxse.tools.registry import ToolRegistry
from tests.fake_tools import (
    AllowAllGate,
    DenyAllGate,
    RecordingSink,
    make_delete_tool,
    make_echo_tool,
    make_write_tool,
)


def test_two_step_read_task() -> None:
    reg = ToolRegistry()
    reg.register(make_echo_tool())
    provider = MockProvider(
        [
            [ToolCallRequest(ToolCall(id="1", name="echo", arguments={"text": "step1"}))],
            [ToolCallRequest(ToolCall(id="2", name="echo", arguments={"text": "step2"}))],
            [TextDelta("All read.")],
        ]
    )
    gate = AllowAllGate()
    res = run_task(
        "read twice",
        history=[],
        provider=provider,
        registry=reg,
        gate=gate,
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=5,
    )
    assert res.stopped == "finished"
    assert res.text == "All read."
    assert gate.actions == []


def test_write_approved_once_across_task() -> None:
    writes: list[str] = []
    reg = ToolRegistry()
    reg.register(make_write_tool(writes))
    gate = AllowAllGate()
    provider = MockProvider(
        [
            [ToolCallRequest(ToolCall(id="1", name="write_note", arguments={"text": "a"}))],
            [ToolCallRequest(ToolCall(id="2", name="write_note", arguments={"text": "b"}))],
            [TextDelta("Wrote both.")],
        ]
    )
    res = run_task(
        "write two notes",
        history=[],
        provider=provider,
        registry=reg,
        gate=gate,
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=5,
    )
    assert res.stopped == "finished"
    assert writes == ["a", "b"]
    assert len(gate.actions) == 1


def test_declined_destructive_action_is_not_run() -> None:
    deleted: list[str] = []
    reg = ToolRegistry()
    reg.register(make_delete_tool(deleted))
    gate = DenyAllGate()
    seen: list[list[Message]] = []
    provider = MockProvider(
        [
            [ToolCallRequest(ToolCall(id="1", name="remove_note", arguments={"target": "x"}))],
            [TextDelta("Understood, skipped.")],
        ],
        seen=seen,
    )
    res = run_task(
        "delete x",
        history=[],
        provider=provider,
        registry=reg,
        gate=gate,
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=5,
    )
    assert res.stopped == "finished"
    assert deleted == []
    assert seen[1][-1].content.startswith("denied:")


def test_chat_history_carried_into_next_turn() -> None:
    reg = ToolRegistry()
    history: list[Message] = []
    seen: list[list[Message]] = []
    p1 = MockProvider([[TextDelta("My name is Maxse.")]], seen=seen)
    p2 = MockProvider([[TextDelta("You asked earlier.")]], seen=seen)

    run_task(
        "Who are you?",
        history=history,
        provider=p1,
        registry=reg,
        gate=AllowAllGate(),
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=5,
    )
    run_task(
        "Remind me",
        history=history,
        provider=p2,
        registry=reg,
        gate=AllowAllGate(),
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=5,
    )
    assert [m.content for m in seen[1][1:]] == ["Who are you?", "My name is Maxse.", "Remind me"]
