"""Safety policy and approval gate."""

from maxse.safety.approval import Action, Approvals, Check, ConsoleGate, Gate
from maxse.safety.policy import (
    MACOS_DENIED,
    WINDOWS_DENIED,
    Guard,
    ToolDenied,
    command_problem,
    path_problem,
    under,
)

__all__ = [
    "Action",
    "Approvals",
    "Check",
    "ConsoleGate",
    "Gate",
    "Guard",
    "MACOS_DENIED",
    "ToolDenied",
    "WINDOWS_DENIED",
    "command_problem",
    "path_problem",
    "under",
]
