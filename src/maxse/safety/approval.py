"""Per-task action approvals and hard policy checks."""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol, TextIO


@dataclass(frozen=True)
class Action:
    """A tool action awaiting an approval decision."""

    tool: str
    risk: str
    summary: str
    sensitive: bool = False


Check = Callable[[Action], str | None]


class Gate(Protocol):
    """Interactive prompt that asks the user to approve an action."""

    def approve(self, action: Action) -> bool:
        """Return True if the user approves the action."""


class ConsoleGate:
    """Prints the action on the console and asks 'Allow? [y/N] '."""

    def __init__(
        self,
        ask: Callable[[str], str] = input,
        stream: TextIO | None = None,
    ) -> None:
        self._ask = ask
        self._stream = stream

    def approve(self, action: Action) -> bool:
        out = sys.stdout if self._stream is None else self._stream
        print(f"[{action.risk}] {action.summary}", file=out)
        try:
            reply = self._ask("Allow? [y/N] ")
        except EOFError:
            return False
        return reply.strip().lower() in {"y", "yes"}


class Approvals:
    """Evaluates checks and risk-based approval rules for a single task."""

    def __init__(self, gate: Gate, checks: Sequence[Check] = ()) -> None:
        self._gate = gate
        self._checks = tuple(checks)
        self._approved_writes: set[str] = set()

    def request(self, action: Action) -> str | None:
        """Return None when allowed, or a denial reason when refused."""
        for check in self._checks:
            reason = check(action)
            if reason is not None:
                return reason

        if action.risk == "read" and not action.sensitive:
            return None

        if action.risk == "write" and not action.sensitive:
            if action.tool in self._approved_writes:
                return None
            if self._gate.approve(action):
                self._approved_writes.add(action.tool)
                return None
            return "the user did not approve it"

        if self._gate.approve(action):
            return None
        return "the user did not approve it"
