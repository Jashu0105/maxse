"""Tests for the shell command tool (POSIX)."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import pytest

from maxse.core.cancel import Cancelled, CancelToken
from maxse.platform.common.detect import OSName
from maxse.safety.policy import Guard
from maxse.tools.registry import ToolRegistry
from maxse.tools.shell import shell_tools

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="uses POSIX sh")


def _setup(tmp_path: Path) -> tuple[Path, Path, ToolRegistry]:
    home = tmp_path / "home"
    home.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    guard = Guard.for_os(cwd=home, home=home, os_name=OSName.OTHER)
    reg = ToolRegistry()
    for t in shell_tools(guard, os_name=OSName.OTHER):
        reg.register(t)
    return home, outside, reg


def test_shell_runs_and_reports_exit_code(tmp_path: Path) -> None:
    _home, _out, reg = _setup(tmp_path)
    tool = reg.get("run_command")
    assert tool is not None
    out = reg.run(tool, {"command": "echo hello && exit 0"}, CancelToken())
    assert out.startswith("exit code 0\nhello")


def test_blocked_command_never_starts(tmp_path: Path) -> None:
    home, _out, reg = _setup(tmp_path)
    tool = reg.get("run_command")
    assert tool is not None
    marker = home / "ran.txt"
    out = reg.run(tool, {"command": f"touch {marker} && rm -rf /"}, CancelToken())
    assert out.startswith("denied:")
    assert not marker.exists()


def test_outside_working_dir_refused(tmp_path: Path) -> None:
    _home, outside, reg = _setup(tmp_path)
    tool = reg.get("run_command")
    assert tool is not None
    out = reg.run(tool, {"command": "pwd", "working_dir": str(outside)}, CancelToken())
    assert out.startswith("denied:")


def test_timeout_stops_slow_command(tmp_path: Path) -> None:
    _home, _out, reg = _setup(tmp_path)
    tool = reg.get("run_command")
    assert tool is not None
    out = reg.run(tool, {"command": "sleep 5", "timeout_seconds": 1}, CancelToken())
    assert "[stopped: the command ran past its time limit]" in out


def test_cancel_kills_process_tree(tmp_path: Path) -> None:
    home, _out, reg = _setup(tmp_path)
    tool = reg.get("run_command")
    assert tool is not None
    pid_file = home / "child.pid"
    cancel = CancelToken()

    def _cancel_when_ready() -> None:
        deadline = time.monotonic() + 5.0
        while not pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.1)
        cancel.cancel()

    thread = threading.Thread(target=_cancel_when_ready, daemon=True)
    thread.start()

    with pytest.raises(Cancelled):
        reg.run(tool, {"command": f"echo $$ > {pid_file}; sleep 10"}, cancel)

    pid = int(pid_file.read_text(encoding="utf-8").strip())
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
