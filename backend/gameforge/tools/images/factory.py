from __future__ import annotations

from gameforge.config import get_settings
from gameforge.tools.images.base import ImageProvider


def resolve_image_provider_name() -> str:
    s = get_settings()
    p = s.image_provider.lower()
    if p == "auto":
        return "openai" if (s.image_api_key or s.openai_api_key) else "procedural"
    return p


def build_image_provider() -> ImageProvider:
    s = get_settings()
    name = resolve_image_provider_name()
    if name == "openai":
        key = s.image_api_key or s.openai_api_key
        if not key:
            raise RuntimeError("IMAGE_PROVIDER=openai but neither IMAGE_API_KEY nor OPENAI_API_KEY is set")
        from gameforge.tools.images.openai_images import OpenAIImageProvider

        return OpenAIImageProvider(key, s.image_base_url or s.openai_base_url, s.image_model)
    from gameforge.tools.images.procedural import ProceduralImageProvider

    return ProceduralImageProvider()
