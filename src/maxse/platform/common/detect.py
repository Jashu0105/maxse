"""Operating-system detection."""

from __future__ import annotations

import sys
from enum import Enum


class OSName(Enum):
    MACOS = "macos"
    WINDOWS = "windows"
    OTHER = "other"


def current_os(platform_name: str | None = None) -> OSName:
    """Return the OS Maxse is running on. Pass platform_name to test other values."""
    name = sys.platform if platform_name is None else platform_name
    if name == "darwin":
        return OSName.MACOS
    if name == "win32":
        return OSName.WINDOWS
    return OSName.OTHER
