"""Platform-specific shell command builders."""

from __future__ import annotations

from maxse.platform.common.detect import OSName, current_os


def shell_argv(command: str, os_name: OSName | None = None) -> list[str]:
    """Return the argv list that executes command on the target OS."""
    target = current_os() if os_name is None else os_name
    if target is OSName.MACOS:
        return ["zsh", "-c", command]
    if target is OSName.WINDOWS:
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command]
    return ["sh", "-c", command]
