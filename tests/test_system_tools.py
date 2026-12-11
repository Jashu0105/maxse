"""Tests for macOS, Windows, and unsupported system tools."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from maxse.core.cancel import CancelToken
from maxse.platform.common.system import SystemActionError, UnsupportedSystem, validate_target
from maxse.platform.macos.system import MacSystem
from maxse.platform.windows.system import WindowsSystem
from maxse.tools.registry import ToolRegistry
from maxse.tools.system import system_tools


class _FakeRunner:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0) -> None:
        self.calls: list[tuple[list[str], str | None, dict[str, str] | None]] = []
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode

    def __call__(
        self,
        argv: Sequence[str],
        *,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append((list(argv), stdin, dict(env) if env is not None else None))
        return subprocess.CompletedProcess(
            args=list(argv),
            returncode=self.returncode,
            stdout=self.stdout,
            stderr=self.stderr,
        )


def test_macos_open_apps_volume_notify_clipboard_and_1743() -> None:
    runner = _FakeRunner(stdout="Finder, Safari, Notes\n")
    mac = MacSystem(runner=runner)

    mac.open_target("Notes")
    assert runner.calls[-1][0] == ["open", "-a", "Notes"]

    mac.open_target("https://example.com")
    assert runner.calls[-1][0] == ["open", "https://example.com"]

    with pytest.raises(SystemActionError):
        validate_target("-flag")
    with pytest.raises(SystemActionError):
        validate_target("bad\nline")

    assert mac.list_running_apps() == ["Finder", "Safari", "Notes"]

    with pytest.raises(SystemActionError):
        mac.set_volume(101)
    with pytest.raises(SystemActionError):
        mac.set_volume(-1)
    mac.set_volume(50)
    assert runner.calls[-1][0] == ["osascript", "-e", "set volume output volume 50"]

    mac.notify("Alert title", 'Body "quoted"')
    argv = runner.calls[-1][0]
    assert argv[-2:] == ["Alert title", 'Body "quoted"']
    assert "Alert title" not in " ".join(argv[:-2])

    mac.write_clipboard("secret clip")
    assert runner.calls[-1][0] == ["pbcopy"]
    assert runner.calls[-1][1] == "secret clip"

    read_runner = _FakeRunner(stdout="clip text")
    assert MacSystem(runner=read_runner).read_clipboard() == "clip text"

    err_runner = _FakeRunner(returncode=1, stderr="execution error: Not authorized (-1743)")
    with pytest.raises(SystemActionError, match="Privacy & Security > Automation"):
        MacSystem(runner=err_runner).list_running_apps()


def test_windows_system_actions_and_gaps(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _FakeRunner(stdout="explorer\nnotepad\n")
    win = WindowsSystem(runner=runner)

    win.notify("Hi", "Body")
    argv, _stdin, env = runner.calls[-1]
    assert argv[0] == "powershell.exe"
    assert env == {"MAXSE_TITLE": "Hi", "MAXSE_MESSAGE": "Body"}
    assert "Body" not in argv[-1]

    assert win.list_running_apps() == ["explorer", "notepad"]

    with pytest.raises(SystemActionError, match="volume keys"):
        win.set_volume(50)

    win.write_clipboard("hello")
    assert runner.calls[-1][2] == {"MAXSE_TEXT": "hello"}

    opened: list[str] = []
    monkeypatch.setattr("os.startfile", lambda target: opened.append(target), raising=False)
    win.open_target("notepad.exe")
    assert opened == ["notepad.exe"]


def test_tool_risk_levels_and_unsupported_system() -> None:
    reg = ToolRegistry()
    for tool in system_tools(UnsupportedSystem()):
        reg.register(tool)

    read_clip = reg.get("read_clipboard")
    write_clip = reg.get("write_clipboard")
    open_t = reg.get("open_target")
    apps = reg.get("list_running_apps")
    assert read_clip is not None and read_clip.risk == "read" and read_clip.sensitive is True
    assert write_clip is not None and write_clip.risk == "write" and write_clip.sensitive is True
    assert open_t is not None and open_t.risk == "system"
    assert apps is not None and apps.risk == "read" and apps.sensitive is False

    out = reg.run(apps, {}, CancelToken())
    assert out == "error: this action is only supported on macOS and Windows"

    # Also verify clipboard via UnsupportedSystem returns error:.
    args: dict[str, Any] = {}
    assert reg.run(read_clip, args, CancelToken()).startswith("error:")
