"""Tests for settings read from environment variables."""

import dataclasses

import pytest

from maxse.core.settings import (
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    DEFAULT_STEP_LIMIT,
    MAX_STEP_LIMIT,
    Settings,
    SettingsError,
)


def test_defaults_when_environment_is_empty() -> None:
    assert Settings.from_env({}) == Settings(
        provider=DEFAULT_PROVIDER, model=DEFAULT_MODEL, step_limit=DEFAULT_STEP_LIMIT
    )


def test_environment_overrides_defaults() -> None:
    settings = Settings.from_env(
        {
            "MAXSE_PROVIDER": "Anthropic",
            "MAXSE_MODEL": "claude-sonnet-5-5",
            "MAXSE_STEP_LIMIT": "10",
        }
    )
    assert settings.provider == "anthropic"
    assert settings.model == "claude-sonnet-5-5"
    assert settings.step_limit == 10


def test_blank_values_fall_back_to_defaults() -> None:
    settings = Settings.from_env(
        {"MAXSE_PROVIDER": "   ", "MAXSE_MODEL": "", "MAXSE_STEP_LIMIT": " "}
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


def test_settings_are_immutable() -> None:
    settings = Settings()
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.model = "another-model"  # type: ignore[misc]
