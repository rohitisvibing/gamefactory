from __future__ import annotations

from gameforge.config import get_settings
from gameforge.tools.images.base import ImageProvider


def resolve_image_provider_name() -> str:
    """IMAGE_PROVIDER: auto | openai | gemini | procedural. `auto` prefers OpenAI, then Gemini, then procedural."""
    s = get_settings()
    p = s.image_provider.lower()
    if p == "auto":
        if s.image_api_key or s.openai_api_key:
            return "openai"
        if s.gemini_api_key:
            return "gemini"
        return "procedural"
    return p


def resolve_image_model(name: str | None = None) -> str:
    s = get_settings()
    name = name or resolve_image_provider_name()
    if name == "openai":
        return s.image_model
    if name == "gemini":
        return s.gemini_image_model
    return "pillow-procedural-v2"


def build_image_provider() -> ImageProvider:
    s = get_settings()
    name = resolve_image_provider_name()
    if name == "openai":
        key = s.image_api_key or s.openai_api_key
        if not key:
            raise RuntimeError("IMAGE_PROVIDER=openai but neither IMAGE_API_KEY nor OPENAI_API_KEY is set")
        from gameforge.tools.images.openai_images import OpenAIImageProvider

        return OpenAIImageProvider(key, s.image_base_url or s.openai_base_url, s.image_model)
    if name == "gemini":
        if not s.gemini_api_key:
            raise RuntimeError("IMAGE_PROVIDER=gemini but GEMINI_API_KEY is not set")
        from gameforge.tools.images.gemini_images import GeminiImageProvider

        return GeminiImageProvider(s.gemini_api_key, s.gemini_image_model, s.gemini_base_url,
                                   cost_per_image=s.gemini_image_cost_usd, api=s.gemini_image_api,
                                   image_size=s.gemini_image_size)
    if name != "procedural":
        raise RuntimeError(f"unknown IMAGE_PROVIDER {name!r} (expected auto, openai, gemini or procedural)")
    from gameforge.tools.images.procedural import ProceduralImageProvider

    return ProceduralImageProvider()
