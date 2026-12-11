"""Tests for shell argvs and macOS/Windows Trash backends."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from maxse.platform.common.detect import OSName
from maxse.platform.common.shell import shell_argv
from maxse.platform.common.trash import TrashError, UnsupportedTrasher, default_trasher
from maxse.platform.macos.trash import MacTrasher, finder_delete_argv
from maxse.platform.windows.trash import (
    FO_DELETE,
    FOF_ALLOWUNDO,
    FOF_NOCONFIRMATION,
    FOF_SILENT,
    SHFILEOPSTRUCTW,
    WindowsTrasher,
    double_null_path,
)


def test_shell_argv_per_platform() -> None:
    assert shell_argv("echo hi", OSName.MACOS) == ["zsh", "-c", "echo hi"]
    assert shell_argv("echo hi", OSName.WINDOWS) == [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "echo hi",
    ]
    assert shell_argv("echo hi", OSName.OTHER) == ["sh", "-c", "echo hi"]


def test_finder_command_passes_path_as_argument() -> None:
    p = Path("/tmp/a;b.txt")
    argv = finder_delete_argv(p)
    assert argv[0] == "osascript"
    assert argv[-1] == str(p)
    assert str(p) not in " ".join(argv[:-1])


def test_macos_trash_success_does_not_use_fallback(tmp_path: Path) -> None:
    item = tmp_path / "gone.txt"
    item.write_text("hi", encoding="utf-8")
    trash_dir = tmp_path / "Trash"

    def fake_run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        item.unlink()
        return subprocess.CompletedProcess(args=list(argv), returncode=0, stdout="", stderr="")

    MacTrasher(run=fake_run, trash_dir=trash_dir).trash(item)
    assert not item.exists()
    assert not trash_dir.exists()


def test_macos_trash_falls_back_when_finder_fails(tmp_path: Path) -> None:
    item = tmp_path / "note.txt"
    item.write_text("hi", encoding="utf-8")
    trash_dir = tmp_path / "Trash"

    def fake_run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=list(argv), returncode=1, stdout="", stderr="err")

    MacTrasher(run=fake_run, trash_dir=trash_dir).trash(item)
    assert not item.exists()
    moved = list(trash_dir.glob("note-*.txt"))
    assert len(moved) == 1
    assert moved[0].read_text(encoding="utf-8") == "hi"


def test_windows_trash_double_null_flags_and_failure(tmp_path: Path) -> None:
    sample = Path("C:\\Users\\Alice\\file.txt")
    assert double_null_path(sample) == "C:\\Users\\Alice\\file.txt\0\0"

    seen: list[SHFILEOPSTRUCTW] = []

    def ok_op(op: SHFILEOPSTRUCTW) -> int:
        seen.append(op)
        return 0

    WindowsTrasher(file_op=ok_op).trash(sample)
    assert len(seen) == 1
    assert seen[0].wFunc == FO_DELETE
    assert seen[0].fFlags == (FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT)

    def fail_op(_op: SHFILEOPSTRUCTW) -> int:
        return 1

    with pytest.raises(TrashError, match="Recycle Bin"):
        WindowsTrasher(file_op=fail_op).trash(sample)

    def abort_op(op: SHFILEOPSTRUCTW) -> int:
        op.fAnyOperationsAborted = 1
        return 0

    with pytest.raises(TrashError, match="Recycle Bin"):
        WindowsTrasher(file_op=abort_op).trash(sample)


def test_default_trasher_on_other_is_unsupported() -> None:
    trasher = default_trasher(OSName.OTHER)
    assert isinstance(trasher, UnsupportedTrasher)
    with pytest.raises(TrashError, match="macOS and Windows"):
        trasher.trash(Path("x"))
