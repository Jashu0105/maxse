"""Tests for console-only logging and redaction."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from maxse.core.logging_setup import REDACTED, UserContent, configure_logging

SOURCE_DIR = Path(__file__).resolve().parents[1] / "src" / "maxse"
FORBIDDEN_IN_SOURCE = ("FileHandler", "basicConfig(", "fileConfig(", "filename=")


def test_user_content_passed_as_an_argument_is_redacted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()
    logging.getLogger("maxse.test").warning("saw %s", UserContent("my private note"))
    err = capsys.readouterr().err
    assert "my private note" not in err
    assert REDACTED in err


def test_user_content_used_as_the_message_is_redacted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()
    logging.getLogger("maxse.test").warning(UserContent("secret body text"))
    err = capsys.readouterr().err
    assert "secret body text" not in err
    assert REDACTED in err


def test_plain_text_passes_through(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    logging.getLogger("maxse.test").warning("plain %s", "value")
    assert "WARNING maxse.test: plain value" in capsys.readouterr().err


def test_info_is_hidden_unless_verbose(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(verbose=False)
    logging.getLogger("maxse.test").