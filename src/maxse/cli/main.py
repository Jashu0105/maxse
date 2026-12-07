"""Command-line entry point for Maxse.

Phase 1: argument parsing, a chat and a run command that don't run tasks yet,
and console-only logging with user content redacted.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from typing import Any

from maxse import __version__
from maxse.core.logging_setup import UserContent, configure_logging
from maxse.core.settings import Settings, SettingsError
from maxse.platform.common import OSName, current_os

NOT_BUILT_YET = "The agent arrives in a later phase. Nothing was run."
DRY_RUN_NOTE = "dry run: no actions taken"

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="maxse",
        description="Maxse: a local-first personal AI assistant.",
    )
    parser.add_argument("--version", action="version", version=f"maxse {__version__}")
    _add_shared_flags(parser, suppress_defaults=False)

    subcommands = parser.add_subparsers(dest="command", metavar="COMMAND")
    run = subcommands.add_parser("run", help="run one task and exit")
    run.add_argument("task", help="the task, in plain language")
    _add_shared_flags(run, suppress_defaults=True)
    return parser


def _add_shared_flags(parser: argparse.ArgumentParser, *, suppress_defaults: bool) -> None:
    # On a subcommand the default is suppressed, so a flag given before the
    # subcommand is not overwritten by the subcommand's own default.
    default: Any = argparse.SUPPRESS if suppress_defaults else False
    parser.add_argument(
        "--verbose",
        action="store_true",
        default=default,
        help="show INFO logs on stderr",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=default,
        help="plan only; run no actions",
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(verbose=bool(getattr(args, "verbose", False)))
    dry_run = bool(getattr(args, "dry_run", False))

    try:
        settings = Settings.from_env()
    except SettingsError as exc:
        print(f"maxse: configuration error: {exc}", file=sys.stderr)
        return 2

    logger.info(
        "settings: provider=%s model=%s step_limit=%d",
        settings.provider,
        settings.model,
        settings.step_limit,
    )
    if current_os() is OSName.OTHER:
        logger.warning("Maxse is built for macOS and Windows. This system is not supported yet.")

    try:
        if args.command == "run":
            return _run_task(args.task, dry_run=dry_run)
        return _chat(dry_run=dry_run)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


def _run_task(task: str, *, dry_run: bool) -> int:
    if not task.strip():
        print("maxse: the task must not be empty", file=sys.stderr)
        return 2
    logger.info("task received: %s", UserContent(task))
    if dry_run:
        print(DRY_RUN_NOTE)
    print(NOT_BUILT_YET)
    return 0


def _chat(*, dry_run: bool) -> int:
    print("Maxse chat. Type a message and press Enter. Press Ctrl+D to quit.")
    if dry_run:
        print(DRY_RUN_NOTE)
    while True:
        try:
            message = input("maxse> ")
        except EOFError:
            print()
            return 0
        if not message.strip():
            continue
        logger.info("chat message received: %s", UserContent(message))
        print(f"you said: {message}")
        print(NOT_BUILT_YET)
