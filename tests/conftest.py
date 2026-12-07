"""Shared test setup."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def _no_maxse_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's MAXSE_* variables out of every test."""
    for name in list(os.environ):
        if name.startswith("MAXSE_"):
            monkeypatch.delenv(name)
