"""Tests for the stateless agent loop."""

from __future__ import annotations

from typing import Any

from maxse.core.agent import DRY_RUN_OBSERVATION, SYSTEM_PROMPT, run_task
from maxse.core.cancel import CancelToken
from maxse.models.base import Message, TextDelta, ToolCall, ToolCallRequest
from maxse.models.mock import MockProvider
from maxse.tools.registry import Tool, ToolRegistry
from tests.fake_tools import AllowAllGate, RecordingSink, make_echo_tool


def test_plain_answer_finishes_in_one_step_with_system_and_user_history() -> None:
    reg = ToolRegistry()
    provider = MockProvider([[TextDelta("Hello "), TextDelta("world.")]])
    history: list[Message] = []
    sink = RecordingSink()

    res = run_task(
        "say hi",
        history=history,
        provider=provider,
        registry=reg,
        gate=AllowAllGate(),
        sink=sink,
        cancel=CancelToken(),
        step_limit=5,
    )

    assert res.text == "Hello world."
    assert res.steps == 1
    assert res.stopped == "finished"
    assert [m.role for m in history] == ["system", "user", "assistant"]
    assert history[0].content == SYSTEM_PROMPT
    assert history[1].content == "say hi"
    assert history[2].content == "Hello world."


def test_tool_result_goes_back_to_the_model() -> None:
    reg = ToolRegistry()
    reg.register(make_echo_tool())
    seen: list[list[Message]] = []
    provider = MockProvider(
        [
            [ToolCallRequest(ToolCall(id="c1", name="echo", arguments={"text": "abc"}))],
            [TextDelta("Got echo.")],
        ],
        seen=seen,
    )
    history: list[Message] = []
    sink = RecordingSink()

    res = run_task(
        "echo abc",
        history=history,
        provider=provider,
        registry=reg,
        gate=AllowAllGate(),
        sink=sink,
        cancel=CancelToken(),
        step_limit=5,
    )

    assert res.stopped == "finished"
    assert res.steps == 2
    assert len(seen) == 2
    tool_msgs = [m for m in seen[1] if m.role == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0].content == "echo: abc"
    assert tool_msgs[0].tool_call_id == "c1"
    assert tool_msgs[0].tool_name == "echo"
    assert sink.steps == ['running echo {"text": "abc"}']


def test_step_limit_stops() -> None:
    reg = ToolRegistry()
    reg.register(make_echo_tool())
    provider = MockProvider(
        [
            [
                TextDelta("step 1"),
                ToolCallRequest(ToolCall(id="1", name="echo", arguments={"text": "a"})),
            ],
            [
                TextDelta("step 2"),
                ToolCallRequest(ToolCall(id="2", name="echo", arguments={"text": "b"})),
            ],
        ]
    )
    history: list[Message] = []
    res = run_task(
        "loop",
        history=history,
        provider=provider,
        registry=reg,
        gate=AllowAllGate(),
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=2,
    )
    assert res.stopped == "step_limit"
    assert res.steps == 2
    assert res.text == "step 2"


def test_cancelling_during_tool_rolls_back_history() -> None:
    cancel = CancelToken()
    reg = ToolRegistry()

    def _cancelling(_args: dict[str, Any], tok: CancelToken) -> str:
        tok.cancel()
        tok.check()
        return "nope"

    reg.register(
        Tool(
            name="slow",
            description="Cancels.",
            parameters={"type": "object", "properties": {}},
            risk="read",
            handler=_cancelling,
        )
    )
    history = [
        Message(role="system", content=SYSTEM_PROMPT),
        Message(role="user", content="prior"),
        Message(role="assistant", content="prior reply"),
    ]
    provider = MockProvider([[ToolCallRequest(ToolCall(id="1", name="slow", arguments={}))]])

    res = run_task(
        "do slow",
        history=history,
        provider=provider,
        registry=reg,
        gate=AllowAllGate(),
        sink=RecordingSink(),
        cancel=cancel,
        step_limit=5,
    )

    assert res.stopped == "cancelled"
    assert len(history) == 3
    assert history[-1].content == "prior reply"


def test_each_task_starts_clean_with_its_own_history() -> None:
    reg = ToolRegistry()
    h1: list[Message] = []
    h2: list[Message] = []

    run_task(
        "one",
        history=h1,
        provider=MockProvider([[TextDelta("r1")]]),
        registry=reg,
        gate=AllowAllGate(),
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=3,
    )
    run_task(
        "two",
        history=h2,
        provider=MockProvider([[TextDelta("r2")]]),
        registry=reg,
        gate=AllowAllGate(),
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=3,
    )
    assert [m.content for m in h1[1:]] == ["one", "r1"]
    assert [m.content for m in h2[1:]] == ["two", "r2"]


def test_dry_run_records_and_runs_nothing() -> None:
    ran: list[str] = []

    def _write_fn(_a: dict[str, Any], _c: CancelToken) -> str:
        ran.append("ran")
        return "ok"

    reg = ToolRegistry()
    reg.register(
        Tool(
            name="write_x",
            description="Write.",
            parameters={"type": "object", "properties": {}},
            risk="write",
            handler=_write_fn,
        )
    )
    gate = AllowAllGate()
    sink = RecordingSink()
    seen: list[list[Message]] = []
    provider = MockProvider(
        [
            [ToolCallRequest(ToolCall(id="1", name="write_x", arguments={}))],
            [TextDelta("dry done")],
        ],
        seen=seen,
    )

    res = run_task(
        "write",
        history=[],
        provider=provider,
        registry=reg,
        gate=gate,
        sink=sink,
        cancel=CancelToken(),
        step_limit=5,
        dry_run=True,
    )
    assert res.stopped == "finished"
    assert ran == []
    assert gate.actions == []
    assert sink.steps == ["would run write_x {}"]
    assert seen[1][-1].content == DRY_RUN_OBSERVATION


def test_bad_arguments_and_unknown_tools_return_error_text_to_model() -> None:
    reg = ToolRegistry()
    reg.register(make_echo_tool())
    seen: list[list[Message]] = []
    provider = MockProvider(
        [
            [
                ToolCallRequest(ToolCall(id="1", name="ghost", arguments={})),
                ToolCallRequest(ToolCall(id="2", name="echo", arguments={})),
            ],
            [TextDelta("recovered")],
        ],
        seen=seen,
    )
    res = run_task(
        "test errors",
        history=[],
        provider=provider,
        registry=reg,
        gate=AllowAllGate(),
        sink=RecordingSink(),
        cancel=CancelToken(),
        step_limit=5,
    )
    assert res.stopped == "finished"
    obs = [m.content for m in seen[1] if m.role == "tool"]
    assert obs[0] == "error: there is no tool named 'ghost'"
    assert obs[1] == "error: missing required argument: text"


def test_system_prompt_identifies_maxse_and_guides_voice_and_identity() -> None:
    assert "Maxse" in SYSTEM_PROMPT
    assert "local-first" in SYSTEM_PROMPT
    assert "/voice" in SYSTEM_PROMPT
    assert "/speak on" in SYSTEM_PROMPT
    assert "/speak off" in SYSTEM_PROMPT
    assert "gmail_search" in SYSTEM_PROMPT
    assert "read_document" in SYSTEM_PROMPT
    assert "open_target" in SYSTEM_PROMPT
    assert "Google Assistant" in SYSTEM_PROMPT
