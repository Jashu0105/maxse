"""Console-only logging with redaction. Maxse writes no log files."""

from __future__ import annotations

import logging
import sys
from collections.abc import Mapping
from typing import Final

REDACTED: Final[str] = "[redacted]"
PACKAGE_LOGGER: Final[str] = "maxse"
_FORMAT: Final[str] = "%(levelname)s %(name)s: %(message)s"


class UserContent(str):
    """Marks text from the user, a file, a web page, or a tool.

    A log record that carries a UserContent value has that value replaced with
    "[redacted]" before it reaches the console.
    """


class RedactUserContent(logging.Filter):
    """Replaces UserContent values in a record, and drops tracebacks.

    Tracebacks are dropped because they can include file paths and values.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, UserContent):
            record.msg = REDACTED
        if isinstance(record.args, tuple):
            record.args = tuple(
                REDACTED if isinstance(arg, UserContent) else arg for arg in record.args
            )
        elif isinstance(record.args, Mapping):
            record.args = {
                key: REDACTED if isinstance(value, UserContent) else value
                for key, value in record.args.items()
            }
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


def configure_logging(*, verbose: bool = False) -> None:
    """Send Maxse log records to stderr. WARNING by default, INFO when verbose."""
    logger = logging.getLogger(PACKAGE_LOGGER)
    for existing in list(logger.handlers):
        logger.removeHandler(existing)

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(_FORMAT))
    handler.addFilter(RedactUserContent())
    logger.addHandler(handler)
    logger.setLevel(logging.INFO if verbose else logging.WARNING)
    logger.propagate = False
