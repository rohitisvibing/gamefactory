from __future__ import annotations

from gameforge.config import get_settings
from gameforge.tools.llm.base import LLMProvider


def resolve_llm_provider_name() -> str:
    s = get_settings()
    p = s.llm_provider.lower()
    if p == "auto":
        if s.anthropic_api_key:
            return "anthropic"
        if s.openai_api_key:
            return "openai"
        return "deterministic"
    return p


def build_llm(model_override: str | None = None) -> LLMProvider | None:
    """Return a configured provider, or None when running in deterministic (no-LLM) mode."""
    s = get_settings()
    name = resolve_llm_provider_name()
    if name == "anthropic":
        if not s.anthropic_api_key:
            raise RuntimeError("LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set")
        from gameforge.tools.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(model_override or s.llm_model, s.anthropic_api_key)
    if name == "openai":
        if not s.openai_api_key:
            raise RuntimeError("LLM_PROVIDER=openai but OPENAI_API_KEY is not set")
        from gameforge.tools.llm.openai_compat import OpenAICompatProvider

        model = model_override if model_override and not model_override.startswith("claude") else s.openai_llm_model
        return OpenAICompatProvider(model, s.openai_api_key, s.openai_base_url)
    return None
