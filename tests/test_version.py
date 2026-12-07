"""The package version and pyproject.toml must agree."""

from __future__ import annotations

import tomllib
from pathlib import Path

import maxse

ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_version_matches_package_version() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == maxse.__version__
