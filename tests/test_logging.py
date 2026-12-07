"""Tests for console-only logging and redaction."""

import inspect
import logging
from pathlib import Path

import pytest

import maxse
from maxse.core.logging_setup import REDACTED, UserContent, configure_logging

SOURCE_DIR = Path(inspect.getfile(maxse)).resolve().parent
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
    logging.getLogger("maxse.test").info("quiet message")
    assert "quiet message" not in capsys.readouterr().err

    configure_logging(verbose=True)
    logging.getLogger("maxse.test").info("loud message")
    assert "loud message" in capsys.readouterr().err


def test_tracebacks_are_dropped(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    try:
        raise ValueError("path /Users/example/notes.txt")
    except ValueError:
        logging.getLogger("maxse.test").error("operation failed", exc_info=True)
    err = capsys.readouterr().err
    assert "operation failed" in err
    assert "Traceback" not in err
    assert "/Users/example" not in err


def test_no_file_handler_is_attached() -> None:
    # pytest attaches its own handlers to the root logger, so compare before and after:
    # Maxse must neither add a file handler nor touch the root logger.
    root_before = list(logging.getLogger().handlers)
    configure_logging(verbose=True)
    maxse_handlers = logging.getLogger("maxse").handlers
    assert not [h for h in maxse_handlers if isinstance(h, logging.FileHandler)]
    assert logging.getLogger().handlers == root_before


def test_source_code_never_sets_up_file_logging() -> None:
    for path in SOURCE_DIR.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for token in FORBIDDEN_IN_SOURCE:
            assert token not in text, f"{path.name} contains {token!r}"
