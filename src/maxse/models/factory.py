"""Build the configured model provider."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping

from maxse.core.settings import Settings
from maxse.models.anthropic import AnthropicProvider
from maxse.models.base import Provider, ProviderError
from maxse.models.ollama import OllamaProvider
from maxse.models.openai_compatible import OpenAICompatibleProvider


def build_provider(
    settings: Settings,
    *,
    confirm_pull: Callable[[str], bool] | None = None,
    ask_secret: Callable[[str], str] | None = None,
    environ: Mapping[str, str] | None = None,
) -> Provider:
    """Create the Provider described by settings, prompting for a secret only if needed."""
    env: Mapping[str, str] = os.environ if environ is None else environ

    if settings.provider == "ollama":
        return OllamaProvider(
            model=settings.model,
            base_url=settings.ollama_url,
            confirm_pull=confirm_pull,
        )

    if settings.provider == "anthropic":
        key = env.get("ANTHROPIC_API_KEY", "").strip()
        if not key and ask_secret is not None:
            key = ask_secret("Anthropic API key: ").strip()
        if not key:
            raise ProviderError("Anthropic requires ANTHROPIC_API_KEY.")
        return AnthropicProvider(api_key=key, model=settings.model)

    if settings.provider == "openai-compatible":
        if not settings.openai_base_url:
            raise ProviderError("OpenAI-compatible provider requires MAXSE_OPENAI_BASE_URL.")
        api_key = env.get("MAXSE_OPENAI_API_KEY", "").strip() or None
        return OpenAICompatibleProvider(
            base_url=settings.openai_base_url,
            model=settings.model,
            api_key=api_key,
        )

    raise ProviderError(f"Unsupported provider: {settings.provider}")
