"""Tests for the command-line interface."""

from __future__ import annotations

import pytest

from maxse import __version__
from maxse.cli import main as cli_main
from maxse.core.settings import Settings
from maxse.models.base import TextDelta, ToolCall, ToolCallRequest
from maxse.models.mock import MockProvider


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli_main.main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_run_prints_the_model_answer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    provider = MockProvider([[TextDelta("All set.")]])
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider)
    assert cli_main.main(["run", "rename my screenshots by date"]) == 0
    assert "All set." in capsys.readouterr().out


def test_dry_run_before_and_after_subcommand(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    provider1 = MockProvider(
        [
            [ToolCallRequest(ToolCall(id="1", name="list_folder", arguments={"path": "."}))],
            [TextDelta("planned")],
        ]
    )
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider1)
    assert cli_main.main(["--dry-run", "run", "check folder"]) == 0
    out1 = capsys.readouterr().out
    assert cli_main.DRY_RUN_NOTE in out1
    assert "would run list_folder" in out1

    provider2 = MockProvider([[TextDelta("done")]])
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider2)
    assert cli_main.main(["run", "check my site", "--dry-run"]) == 0
    assert cli_main.DRY_RUN_NOTE in capsys.readouterr().out


def test_empty_task_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main.main(["run", "   "]) == 2
    assert "must not be empty" in capsys.readouterr().err


def test_chat_keeps_history_between_messages(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[list[object]] = []
    provider = MockProvider(
        [
            [TextDelta("first reply")],
            [TextDelta("second reply")],
        ],
        seen=seen,  # type: ignore[arg-type]
    )
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: provider)

    replies = iter(["hello maxse", "follow up"])

    def fake_input(prompt: str = "") -> str:
        try:
            return next(replies)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", fake_input)
    assert cli_main.main([]) == 0
    out = capsys.readouterr().out
    assert "first reply" in out
    assert "second reply" in out
    assert len(seen) == 2
    assert len(seen[1]) > len(seen[0])


def test_ctrl_c_exits_cleanly_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli_main, "build_provider", lambda *_a, **_kw: MockProvider([]))

    def interrupted(prompt: str = "") -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupted)
    assert cli_main.main([]) == 130
    assert "Traceback" not in capsys.readouterr().err


def test_invalid_setting_exits_with_a_clear_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MAXSE_STEP_LIMIT", "0")
    assert cli_main.main(["run", "anything"]) == 2
    assert "MAXSE_STEP_LIMIT" in capsys.readouterr().err


def test_unreachable_model_exits_3_with_not_running(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MAXSE_OLLAMA_URL", "http://127.0.0.1:9")
    assert cli_main.main(["run", "hello"]) == 3
    err = capsys.readouterr().err
    assert "not running" in err.lower()


def test_verbose_logs_never_show_the_task_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        cli_main,
        "build_provider",
        lambda *_a, **_kw: MockProvider([[TextDelta("ok")]]),
    )
    secret = "draft a letter about my medical results"
    assert cli_main.main(["--verbose", "run", secret]) == 0
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err
    assert "[redacted]" in captured.err


def test_provider_flag_overrides_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAXSE_PROVIDER", "ollama")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    seen_providers: list[str] = []

    def fake_build(settings: Settings, **_kw: object) -> MockProvider:
        seen_providers.append(settings.provider)
        return MockProvider([[TextDelta("ok")]])

    monkeypatch.setattr(cli_main, "build_provider", fake_build)
    assert cli_main.main(["run", "hi", "--provider", "anthropic"]) == 0
    assert seen_providers == ["anthropic"]
