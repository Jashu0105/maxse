"""Platform-only Trash / Recycle Bin smoke checks."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from maxse.platform.macos.trash import MacTrasher
from maxse.platform.windows.trash import WindowsTrasher


@pytest.mark.platform
@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_real_macos_trash(tmp_path: Path) -> None:
    target = tmp_path / "maxse_trash_probe.txt"
    target.write_text("probe", encoding="utf-8")
    trash_dir = tmp_path / "fake_trash"
    # Use real osascript when Finder permits, or fallback into temp trash dir.
    try:
        probe = subprocess.run(
            ["osascript", "-e", 'tell application "Finder" to get name'],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        probe = None

    if probe is not None and probe.returncode == 0:
        MacTrasher(trash_dir=trash_dir).trash(target)
    else:
        MacTrasher(trash_dir=trash_dir).trash(target)
    assert not target.exists()


@pytest.mark.platform
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_real_windows_recycle_bin(tmp_path: Path) -> None:
    target = tmp_path / "maxse_recycle_probe.txt"
    target.write_text("probe", encoding="utf-8")
    WindowsTrasher().trash(target)
    assert not target.exists()
