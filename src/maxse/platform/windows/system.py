"""Windows system backend using PowerShell and os.startfile."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence

from maxse.platform.common.detect import OSName
from maxse.platform.common.shell import shell_argv
from maxse.platform.common.system import CommandRunner, SystemActionError, validate_target


def _default_runner(
    argv: Sequence[str],
    *,
    stdin: str | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged_env: dict[str, str] | None = None
    if env is not None:
        merged_env = dict(os.environ)
        merged_env.update(env)
    return subprocess.run(
        list(argv),
        input=stdin,
        env=merged_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


class WindowsSystem:
    """System actions implemented natively for Windows 11."""

    def __init__(self, runner: CommandRunner | None = None) -> None:
        self._runner = _default_runner if runner is None else runner

    def _ps(
        self,
        script: str,
        *,
        action: str,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        argv = shell_argv(script, OSName.WINDOWS)
        try:
            result = self._runner(argv, stdin=None, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SystemActionError(f"Windows could not {action}.") from exc
        if result.returncode != 0:
            raise SystemActionError(f"Windows could not {action}.")
        return result

    def open_target(self, target: str) -> None:
        cleaned = validate_target(target)
        startfile = getattr(os, "startfile", None)
        if startfile is None:
            raise SystemActionError("opening items is only available on Windows")
        try:
            startfile(cleaned)
        except OSError as exc:
            raise SystemActionError("Windows could not open that item.") from exc

    def list_running_apps(self) -> list[str]:
        result = self._ps(
            "Get-Process | Where-Object { $_.MainWindowTitle } | "
            "Select-Object -ExpandProperty ProcessName",
            action="list running apps",
        )
        return [line.strip() for line in result.stdout.splitlines() if line.strip()]

    def set_volume(self, level: int) -> None:
        raise SystemActionError(
            "setting an exact volume isn't available on Windows yet. "
            "Use the volume keys on your keyboard instead."
        )

    def notify(self, title: str, message: str) -> None:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            "$n.Visible = $true; "
            "$n.ShowBalloonTip(6000, $env:MAXSE_TITLE, $env:MAXSE_MESSAGE, "
            "[System.Windows.Forms.ToolTipIcon]::Info); "
            "Start-Sleep -Seconds 6; "
            "$n.Dispose()"
        )
        self._ps(
            script,
            action="show a notification",
            env={"MAXSE_TITLE": title, "MAXSE_MESSAGE": message},
        )

    def read_clipboard(self) -> str:
        result = self._ps("Get-Clipboard -Raw", action="read the clipboard")
        return result.stdout

    def write_clipboard(self, text: str) -> None:
        self._ps(
            "Set-Clipboard -Value $env:MAXSE_TEXT",
            action="write to the clipboard",
            env={"MAXSE_TEXT": text},
        )
