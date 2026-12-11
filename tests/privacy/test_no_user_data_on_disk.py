"""Privacy test: a Maxse session must leave no files on disk.

Each command runs in a subprocess whose home, temp, and XDG directories point at
an empty sandbox. The sandbox must still be empty afterwards. CI runs this on
macOS and Windows.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
AGENT_SESSION = Path(__file__).resolve().with_name("agent_session.py")

# Only these variables are inherited. Inheriting everything could hide writes
# that depend on the developer's own settings.
INHERITED_ENV = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC")

# Every variable that tells a program where to put files points at the sandbox.
SANDBOXED_ENV = (
    "HOME",
    "USERPROFILE",
    "TMPDIR",
    "TEMP",
    "TMP",
    "APPDATA",
    "LOCALAPPDATA",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
    "XDG_STATE_HOME",
    "XDG_RUNTIME_DIR",
)

SESSIONS: list[tuple[list[str], str | None, int]] = [
    (["--version"], None, 0),
    (["run", "rename my screenshots by date"], None, 3),
    (["--dry-run", "run", "summarize last week's invoices"], None, 3),
    (["run", "check my site", "--dry-run"], None, 3),
    ([], "hello maxse\n", 0),
]


@pytest.fixture
def sandbox(tmp_path: Path) -> Path:
    box = tmp_path / "sandbox"
    box.mkdir()
    return box


def _sandbox_env(sandbox: Path) -> dict[str, str]:
    env = {name: os.environ[name] for name in INHERITED_ENV if name in os.environ}
    env.update({name: str(sandbox) for name in SANDBOXED_ENV})
    env.update(
        PYTHONPATH=str(SRC),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        MAXSE_OLLAMA_URL="http://127.0.0.1:9",
    )
    return env


def _run(
    args: Sequence[str], *, sandbox: Path, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "maxse", *args],
        cwd=sandbox,
        env=_sandbox_env(sandbox),
        input=stdin if stdin is not None else "",
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize(("args", "stdin", "expected_code"), SESSIONS)
def test_session_leaves_no_files_behind(
    sandbox: Path,
    args: list[str],
    stdin: str | None,
    expected_code: int,
) -> None:
    result = _run(args, sandbox=sandbox, stdin=stdin)
    assert result.returncode == expected_code, result.stderr
    leftovers = sorted(sandbox.rglob("*"))
    assert leftovers == [], f"Maxse left files behind: {leftovers}"


def test_verbose_logs_redact_task_text_and_write_nothing(sandbox: Path) -> None:
    secret = "find the offer letter for Jordan Example"
    result = _run(["--verbose", "run", secret], sandbox=sandbox)
    assert result.returncode == 3, result.stderr
    assert secret not in result.stdout + result.stderr
    assert "[redacted]" in result.stderr
    assert list(sandbox.rglob("*")) == []


def test_agent_session_leaves_no_files_behind(sandbox: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(AGENT_SESSION)],
        cwd=sandbox,
        env=_sandbox_env(sandbox),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "done" in result.stdout
    assert list(sandbox.rglob("*")) == []
