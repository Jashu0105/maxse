"""Shared OS system action interface and target validation."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from typing import Protocol

from maxse.platform.common.detect import OSName, current_os

MAX_TARGET_LENGTH = 300


class SystemActionError(Exception):
    """Raised when an OS action fails or receives an invalid target."""


def validate_target(target: str) -> str:
    """Validate an application name or http/https URL."""
    cleaned = target.strip()
    if (
        not cleaned
        or len(cleaned) > MAX_TARGET_LENGTH
        or cleaned.startswith("-")
        or any(ch in target for ch in ("\r", "\n", "\0"))
    ):
        raise SystemActionError("that is not an app name or web address Maxse can open")
    return cleaned


class CommandRunner(Protocol):
    """Executes an external command without invoking a shell."""

    def __call__(
        self,
        argv: Sequence[str],
        *,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run argv and return CompletedProcess."""


class SystemBackend(Protocol):
    """OS-specific actions for apps, volume, notifications, and clipboard."""

    def open_target(self, target: str) -> None: ...

    def list_running_apps(self) -> list[str]: ...

    def set_volume(self, level: int) -> None: ...

    def notify(self, title: str, message: str) -> None: ...

    def read_clipboard(self) -> str: ...

    def write_clipboard(self, text: str) -> None: ...


class UnsupportedSystem:
    """System backend for operating systems other than macOS and Windows."""

    _MSG = "this action is only supported on macOS and Windows"

    def open_target(self, target: str) -> None:
        raise SystemActionError(self._MSG)

    def list_running_apps(self) -> list[str]:
        raise SystemActionError(self._MSG)

    def set_volume(self, level: int) -> None:
        raise SystemActionError(self._MSG)

    def notify(self, title: str, message: str) -> None:
        raise SystemActionError(self._MSG)

    def read_clipboard(self) -> str:
        raise SystemActionError(self._MSG)

    def write_clipboard(self, text: str) -> None:
        raise SystemActionError(self._MSG)


def default_system(os_name: OSName | None = None) -> SystemBackend:
    """Return the SystemBackend for the given or current OS."""
    target = current_os() if os_name is None else os_name
    if target is OSName.MACOS:
        from maxse.platform.macos.system import MacSystem

        return MacSystem()
    if target is OSName.WINDOWS:
        from maxse.platform.windows.system import WindowsSystem

        return WindowsSystem()
    return UnsupportedSystem()
