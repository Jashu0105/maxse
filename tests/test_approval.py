"""Tests for risk-tiered approvals, checks, and ConsoleGate."""

from __future__ import annotations

import io

import pytest

from maxse.safety.approval import Action, Approvals, ConsoleGate


class _ScriptGate:
    def __init__(self, answers: list[bool]) -> None:
        self._answers = iter(answers)
        self.asked: list[Action] = []

    def approve(self, action: Action) -> bool:
        self.asked.append(action)
        return next(self._answers)


def test_reads_run_without_asking() -> None:
    gate = _ScriptGate([])
    approvals = Approvals(gate)
    assert approvals.request(Action(tool="read_file", risk="read", summary="read a.txt")) is None
    assert gate.asked == []


def test_write_asked_once_per_task_and_resets_next_task() -> None:
    gate = _ScriptGate([True, True])
    task1 = Approvals(gate)
    assert task1.request(Action(tool="create_file", risk="write", summary="1")) is None
    assert task1.request(Action(tool="create_file", risk="write", summary="2")) is None
    assert len(gate.asked) == 1

    task2 = Approvals(gate)
    assert task2.request(Action(tool="create_file", risk="write", summary="3")) is None
    assert len(gate.asked) == 2


def test_declined_write_is_asked_again() -> None:
    gate = _ScriptGate([False, True])
    approvals = Approvals(gate)
    assert (
        approvals.request(Action(tool="create_file", risk="write", summary="1"))
        == "the user did not approve it"
    )
    assert approvals.request(Action(tool="create_file", risk="write", summary="2")) is None
    assert len(gate.asked) == 2


@pytest.mark.parametrize("risk", ["destructive", "external", "system"])
def test_high_risk_actions_ask_every_time(risk: str) -> None:
    gate = _ScriptGate([True, True])
    approvals = Approvals(gate)
    assert approvals.request(Action(tool="t", risk=risk, summary="1")) is None
    assert approvals.request(Action(tool="t", risk=risk, summary="2")) is None
    assert len(gate.asked) == 2


def test_sensitive_reads_ask_every_time() -> None:
    gate = _ScriptGate([True, False])
    approvals = Approvals(gate)
    assert (
        approvals.request(Action(tool="read_clipboard", risk="read", summary="1", sensitive=True))
        is None
    )
    assert (
        approvals.request(Action(tool="read_clipboard", risk="read", summary="2", sensitive=True))
        == "the user did not approve it"
    )
    assert len(gate.asked) == 2


def test_check_denies_outright() -> None:
    gate = _ScriptGate([])

    def _deny_all(_action: Action) -> str | None:
        return "blocked by policy"

    approvals = Approvals(gate, checks=(_deny_all,))
    assert (
        approvals.request(Action(tool="read_file", risk="read", summary="1")) == "blocked by policy"
    )
    assert gate.asked == []


def test_console_gate_shows_action_and_defaults_to_no() -> None:
    buf = io.StringIO()
    gate_default = ConsoleGate(ask=lambda _p: "", stream=buf)
    act = Action(tool="delete_item", risk="destructive", summary="rm foo")
    assert gate_default.approve(act) is False
    assert "[destructive] rm foo" in buf.getvalue()

    gate_yes = ConsoleGate(ask=lambda _p: "Yes", stream=io.StringIO())
    assert gate_yes.approve(act) is True
