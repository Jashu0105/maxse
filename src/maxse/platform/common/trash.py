"""Trash / Recycle Bin abstraction shared across platforms."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from maxse.platform.common.detect import OSName, current_os


class TrashError(Exception):
    """Raised when an item cannot be moved to the Trash or Recycle Bin."""


class Trasher(Protocol):
    """Moves files or folders to the OS Trash / Recycle Bin."""

    def trash(self, path: Path) -> None:
        """Move path to the Trash or Recycle Bin."""


class UnsupportedTrasher:
    """Trash backend for operating systems other than macOS and Windows."""

    def trash(self, path: Path) -> None:
        raise TrashError("moving items to the Trash is only supported on macOS and Windows")


def default_trasher(os_name: OSName | None = None) -> Trasher:
    """Return the Trash backend for the given or current OS."""
    target = current_os() if os_name is None else os_name
    if target is OSName.MACOS:
        from maxse.platform.macos.trash import MacTrasher

        return MacTrasher()
    if target is OSName.WINDOWS:
        from maxse.platform.windows.trash import WindowsTrasher

        return WindowsTrasher()
    return UnsupportedTrasher()
