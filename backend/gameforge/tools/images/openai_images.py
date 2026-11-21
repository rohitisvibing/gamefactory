"""OpenAI Images API provider (gpt-image-1 or any compatible `/images/generations` endpoint)."""

from __future__ import annotations

import base64
from typing import Any

import httpx

from gameforge.tools.images.base import GeneratedImage, ImageGenerationError, ImageProvider

# Rough per-image estimates (USD) for gpt-image-1 at medium quality.
_COST = {"1024x1024": 0.042, "1024x1536": 0.063, "1536x1024": 0.063}


def _closest_size(w: int, h: int) -> str:
    r = w / max(h, 1)
    if r > 1.2:
        return "1536x1024"
    if r < 0.83:
        return "1024x1536"
    return "1024x1024"


class OpenAIImageProvider(ImageProvider):
    name = "openai_images"
    provenance = "ai"

    def __init__(self, api_key: str, base_url: str, model: str = "gpt-image-1", quality: str = "medium") -> None:
        self._key = api_key
        self._base = base_url.rstrip("/")
        self.model = model
        self.quality = quality

    def generate(self, prompt: str, width: int, height: int, transparent: bool,
                 hints: dict[str, Any] | None = None) -> GeneratedImage:
        size = _closest_size(width, height)
        body: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "size": size,
            "n": 1,
            "quality": self.quality,
            "output_format": "png",
            "background": "transparent" if transparent else "opaque",
        }
        try:
            r = httpx.post(f"{self._base}/images/generations", json=body,
                           headers={"Authorization": f"Bearer {self._key}"}, timeout=300)
        except httpx.HTTPError as exc:
            raise ImageGenerationError(f"image API connection error: {exc}") from exc
        if r.status_code >= 400:
            raise ImageGenerationError(f"image API error {r.status_code}: {r.text[:400]}")
        item = r.json()["data"][0]
        if "b64_json" in item:
            png = base64.b64decode(item["b64_json"])
        elif "url" in item:
            png = httpx.get(item["url"], timeout=120).content
        else:
            raise ImageGenerationError("image API returned no image data")
        return GeneratedImage(png=png, provider=self.name, model=self.model, provenance="ai",
                              meta={"requested_size": size, "quality": self.quality},
                              cost_usd=_COST.get(size, 0.05))
