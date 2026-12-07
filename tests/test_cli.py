"""Tests for the Phase 1 command line."""

from __future__ import annotations

import pytest

from maxse import __version__
from maxse.cli.main import DRY_RUN_NOTE, NOT_BUILT_YET, main


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_run_accepts_a_task_and_says_the_agent_is_not_built(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["run", "rename my screenshots by date"]) == 0
    out = capsys.readouterr().out
    assert NOT_BUILT_YET in out
    assert DRY_RUN_NOTE not in out


def test_dry_run_before_the_subcommand_prints_the_note(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--dry-run", "run", "check my site"]) == 0
    assert DRY_RUN_NOTE in capsys.readouterr().out


def test_dry_run_after_the_subcommand_prints_the_note(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["run", "check my site", "--dry-run"]) == 0
    assert DRY_RUN_NOTE in capsys.readouterr().out


def test_empty_task_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "   "]) == 2
    assert "must not be empty" in capsys.readouterr().err


def test_chat_echoes_messages_and_exits_at_end_of_input(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    replies = iter(["hello maxse"])

    def fake_input(prompt: str = "") -> str:
        try:
            return next(replies)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", fake_input)
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "you said: hello maxse" in out
    assert NOT_BUILT_YET in out


def test_ctrl_c_exits_cleanly_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupted(prompt: str = "") -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupted)
    assert main([]) == 130
    assert "Traceback" not in capsys.readouterr().err


def test_invalid_setting_exits_with_a_clear_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MAXSE_STEP_LIMIT", "0")
    assert main(["run", "anything"]) == 2
    assert "MAXSE_STEP_LIMIT" in capsys.readouterr().err


def test_verbose_logs_never_show_the_task_text(capsys: pytest.CaptureFixture[str]) -> None:
    secret = "draft a letter about my medical results"
    assert main(["--verbose", "run", secret]) == 0
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err
    assert "[redacted]" in captured.err
