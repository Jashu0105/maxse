"""Runtime settings, read from environment variables. Held in memory only."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

SUPPORTED_PROVIDERS: frozenset[str] = frozenset({"ollama", "anthropic", "openai-compatible"})
DEFAULT_PROVIDER = "ollama"
DEFAULT_MODEL = "llama3.2:3b"
DEFAULT_STEP_LIMIT = 25
MAX_STEP_LIMIT = 500


class SettingsError(ValueError):
    """An environment variable holds a value Maxse can't use."""


@dataclass(frozen=True)
class Settings:
    provider: str = DEFAULT_PROVIDER
    model: str = DEFAULT_MODEL
    step_limit: int = DEFAULT_STEP_LIMIT

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        env: Mapping[str, str] = os.environ if environ is None else environ

        provider = (_text(env, "MAXSE_PROVIDER") or DEFAULT_PROVIDER).lower()
        if provider not in SUPPORTED_PROVIDERS:
            allowed = ", ".join(sorted(SUPPORTED_PROVIDERS))
            raise SettingsError(f"MAXSE_PROVIDER must be one of: {allowed}. Got {provider!r}.")

        model = _text(env, "MAXSE_MODEL") or DEFAULT_MODEL
        return cls(provider=provider, model=model, step_limit=_step_limit(env))


def _text(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(name, "").strip()
    return value or None


def _step_limit(env: Mapping[str, str]) -> int:
    raw = _text(env, "MAXSE_STEP_LIMIT")
    if raw is None:
        return DEFAULT_STEP_LIMIT
    try:
        value = int(raw)
    except ValueError as exc:
        raise SettingsError(f"MAXSE_STEP_LIMIT must be a whole number. Got {raw!r}.") from exc
    if not 1 <= value <= MAX_STEP_LIMIT:
        raise SettingsError(
            f"MAXSE_STEP_LIMIT must be between 1 and {MAX_STEP_LIMIT}. Got {value}."
        )
    return value
