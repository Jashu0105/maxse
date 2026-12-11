"""Tests for settings read from environment variables."""

from __future__ import annotations

import dataclasses

import pytest

from maxse.core.settings import (
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_MODEL,
    DEFAULT_OLLAMA_URL,
    DEFAULT_PROVIDER,
    DEFAULT_STEP_LIMIT,
    MAX_STEP_LIMIT,
    Settings,
    SettingsError,
)


def test_defaults_when_environment_is_empty() -> None:
    assert Settings.from_env({}) == Settings(
        provider=DEFAULT_PROVIDER,
        model=DEFAULT_MODEL,
        step_limit=DEFAULT_STEP_LIMIT,
        ollama_url=DEFAULT_OLLAMA_URL,
        openai_base_url=None,
    )


def test_environment_overrides_defaults() -> None:
    settings = Settings.from_env(
        {
            "MAXSE_PROVIDER": "Anthropic",
            "MAXSE_MODEL": "claude-sonnet-5-5",
            "MAXSE_STEP_LIMIT": "10",
            "MAXSE_OLLAMA_URL": "http://127.0.0.1:11435/",
        }
    )
    assert settings.provider == "anthropic"
    assert settings.model == "claude-sonnet-5-5"
    assert settings.step_limit == 10
    assert settings.ollama_url == "http://127.0.0.1:11435"


def test_blank_values_fall_back_to_defaults() -> None:
    settings = Settings.from_env(
        {
            "MAXSE_PROVIDER": "   ",
            "MAXSE_MODEL": "",
            "MAXSE_STEP_LIMIT": " ",
            "MAXSE_OLLAMA_URL": "   ",
        }
    )
    assert settings == Settings()


@pytest.mark.parametrize("value", ["0", str(MAX_STEP_LIMIT + 1), "-3"])
def test_step_limit_outside_range_is_rejected(value: str) -> None:
    with pytest.raises(SettingsError, match="MAXSE_STEP_LIMIT"):
        Settings.from_env({"MAXSE_STEP_LIMIT": value})


def test_step_limit_must_be_a_whole_number() -> None:
    with pytest.raises(SettingsError, match="whole number"):
        Settings.from_env({"MAXSE_STEP_LIMIT": "many"})


def test_unknown_provider_is_rejected() -> None:
    with pytest.raises(SettingsError, match="MAXSE_PROVIDER"):
        Settings.from_env({"MAXSE_PROVIDER": "carrier-pigeon"})


def test_anthropic_uses_default_model() -> None:
    settings = Settings.from_env({"MAXSE_PROVIDER": "anthropic"})
    assert settings.provider == "anthropic"
    assert settings.model == DEFAULT_ANTHROPIC_MODEL


def test_openai_compatible_requires_base_url_and_model() -> None:
    with pytest.raises(SettingsError, match="MAXSE_MODEL"):
        Settings.from_env(
            {
                "MAXSE_PROVIDER": "openai-compatible",
                "MAXSE_OPENAI_BASE_URL": "http://127.0.0.1:8000/v1",
            }
        )
    with pytest.raises(SettingsError, match="MAXSE_OPENAI_BASE_URL"):
        Settings.from_env(
            {
                "MAXSE_PROVIDER": "openai-compatible",
                "MAXSE_MODEL": "local-llama",
            }
        )
    settings = Settings.from_env(
        {
            "MAXSE_PROVIDER": "openai-compatible",
            "MAXSE_MODEL": "local-llama",
            "MAXSE_OPENAI_BASE_URL": "http://127.0.0.1:8000/v1/",
        }
    )
    assert settings.model == "local-llama"
    assert settings.openai_base_url == "http://127.0.0.1:8000/v1"


def test_settings_are_immutable() -> None:
    settings = Settings()
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.model = "another-model"  # type: ignore[misc]
