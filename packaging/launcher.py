"""Packaged app entry point for PyInstaller bundles."""

from __future__ import annotations

import sys

from maxse.cli.main import main


def _default_args() -> list[str]:
    if sys.platform == "darwin":
        return ["menubar"]
    if sys.platform == "win32":
        return ["tray"]
    return ["gui"]


if __name__ == "__main__":
    args = sys.argv[1:] if len(sys.argv) > 1 else _default_args()
    sys.exit(main(args))
