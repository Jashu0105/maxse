"""macOS Trash backend using Finder with ~/.Trash fallback."""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from maxse.platform.common.trash import TrashError

Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


def _default_run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(argv),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def finder_delete_argv(path: Path) -> list[str]:
    """Return the osascript argv that asks Finder to move path to the Trash."""
    return [
        "osascript",
        "-e",
        "on run argv",
        "-e",
        'tell application "Finder" to delete (POSIX file (item 1 of argv) as alias)',
        "-e",
        "end run",
        str(path),
    ]


class MacTrasher:
    """Moves items to the macOS Trash via Finder, falling back to ~/.Trash."""

    def __init__(
        self,
        *,
        run: Runner | None = None,
        trash_dir: Path | None = None,
    ) -> None:
        self._run = _default_run if run is None else run
        self._trash_dir = trash_dir

    def _target_trash_dir(self) -> Path:
        return Path.home() / ".Trash" if self._trash_dir is None else self._trash_dir

    def trash(self, path: Path) -> None:
        try:
            result = self._run(finder_delete_argv(path))
        except (OSError, subprocess.TimeoutExpired):
            result = None

        if (
            result is not None
            and result.returncode == 0
            and not path.exists()
            and not path.is_symlink()
        ):
            return

        trash_dir = self._target_trash_dir()
        dest = trash_dir / f"{path.stem}-{time.time_ns()}{path.suffix}"
        try:
            trash_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(dest))
        except OSError as exc:
            raise TrashError("macOS could not move that item to the Trash.") from exc
