"""Runtime settings, read from environment variables. Held in memory only."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

SUPPORTED_PROVIDERS: frozenset[str] = frozenset({"ollama", "anthropic", "openai-compatible"})
DEFAULT_PROVIDER = "ollama"
DEFAULT_MODEL = "llama3.2:3b"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_STEP_LIMIT = 25
MAX_STEP_LIMIT = 500


class SettingsError(ValueError):
    """An environment variable holds a value Maxse can't use."""


@dataclass(frozen=True)
class Settings:
    provider: str = DEFAULT_PROVIDER
    model: str = DEFAULT_MODEL
    step_limit: int = DEFAULT_STEP_LIMIT
    ollama_url: str = DEFAULT_OLLAMA_URL
    openai_base_url: str | None = None
    vision_model: str | None = None

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        provider_override: str | None = None,
    ) -> Settings:
        env: Mapping[str, str] = os.environ if environ is None else environ

        raw_provider = provider_override if provider_override else _text(env, "MAXSE_PROVIDER")
        provider = (raw_provider or DEFAULT_PROVIDER).lower()
        if provider not in SUPPORTED_PROVIDERS:
            allowed = ", ".join(sorted(SUPPORTED_PROVIDERS))
            raise SettingsError(f"MAXSE_PROVIDER must be one of: {allowed}. Got {provider!r}.")

        model = _resolve_model(env, provider)
        ollama_url = (_text(env, "MAXSE_OLLAMA_URL") or DEFAULT_OLLAMA_URL).rstrip("/")
        openai_base_url_raw = _text(env, "MAXSE_OPENAI_BASE_URL")
        openai_base_url = openai_base_url_raw.rstrip("/") if openai_base_url_raw else None

        if provider == "openai-compatible" and not openai_base_url:
            raise SettingsError(
                "MAXSE_OPENAI_BASE_URL is required when MAXSE_PROVIDER is 'openai-compatible'."
            )

        return cls(
            provider=provider,
            model=model,
            step_limit=_step_limit(env),
            ollama_url=ollama_url,
            openai_base_url=openai_base_url,
            vision_model=_text(env, "MAXSE_VISION_MODEL"),
        )


def _resolve_model(env: Mapping[str, str], provider: str) -> str:
    explicit = _text(env, "MAXSE_MODEL")
    if explicit is not None:
        return explicit
    if provider == "ollama":
        return DEFAULT_MODEL
    if provider == "anthropic":
        return DEFAULT_ANTHROPIC_MODEL
    raise SettingsError("MAXSE_MODEL is required when MAXSE_PROVIDER is 'openai-compatible'.")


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
