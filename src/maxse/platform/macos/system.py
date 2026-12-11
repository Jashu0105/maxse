"""macOS system backend (apps, volume, notifications, clipboard)."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence

from maxse.platform.common.system import CommandRunner, SystemActionError, validate_target

_AUTOMATION_MSG = (
    "macOS is blocking Maxse from controlling that app. "
    "Open System Settings > Privacy & Security > Automation, "
    "and turn on the app Maxse is trying to control."
)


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


class MacSystem:
    """System actions implemented via macOS native tools."""

    def __init__(self, runner: CommandRunner | None = None) -> None:
        self._runner = _default_runner if runner is None else runner

    def _exec(
        self,
        argv: Sequence[str],
        *,
        action: str,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        try:
            result = self._runner(argv, stdin=stdin, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SystemActionError(f"macOS could not {action}.") from exc
        if result.returncode != 0:
            if "-1743" in (result.stderr or ""):
                raise SystemActionError(_AUTOMATION_MSG)
            raise SystemActionError(f"macOS could not {action}.")
        return result

    def open_target(self, target: str) -> None:
        cleaned = validate_target(target)
        if cleaned.lower().startswith(("http://", "https://")):
            argv = ["open", cleaned]
        else:
            argv = ["open", "-a", cleaned]
        self._exec(argv, action="open that item")

    def list_running_apps(self) -> list[str]:
        result = self._exec(
            [
                "osascript",
                "-e",
                (
                    'tell application "System Events" to get name of every process '
                    "whose background only is false"
                ),
            ],
            action="list running apps",
        )
        return [part.strip() for part in result.stdout.split(",") if part.strip()]

    def set_volume(self, level: int) -> None:
        if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 100:
            raise SystemActionError("volume must be a whole number from 0 to 100")
        self._exec(
            ["osascript", "-e", f"set volume output volume {level}"],
            action="set the volume",
        )

    def notify(self, title: str, message: str) -> None:
        self._exec(
            [
                "osascript",
                "-e",
                "on run argv",
                "-e",
                "display notification (item 2 of argv) with title (item 1 of argv)",
                "-e",
                "end run",
                title,
                message,
            ],
            action="show a notification",
        )

    def read_clipboard(self) -> str:
        result = self._exec(["pbpaste"], action="read the clipboard")
        return result.stdout

    def write_clipboard(self, text: str) -> None:
        self._exec(["pbcopy"], action="write to the clipboard", stdin=text)
