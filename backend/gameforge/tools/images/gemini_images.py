"""Google Gemini image generation (Nano Banana family, default `gemini-nano-banana-2.1`).

Two request styles are supported:
* ``interactions`` (default): ``POST /v1beta/interactions`` with ``response_format: {type: image, ...}``, the API
  the current Gemini docs use for the Nano Banana 2.x models.
* ``generate_content`` (legacy): ``POST /v1beta/models/{model}:generateContent`` with
  ``generationConfig.responseModalities = ["IMAGE"]``, for older models such as gemini-2.5-flash-image.

Gemini image models return opaque images. For sprites that need transparency we ask for the subject on a flat
pure-magenta (#FF00FF) backdrop and key it out locally (see `processing.remove_flat_background`).
"""

from __future__ import annotations

import base64
from typing import Any

import httpx
from PIL import Image

from gameforge.tools.images import processing as proc
from gameforge.tools.images.base import GeneratedImage, ImageGenerationError, ImageProvider

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
KEY_COLOR = (255, 0, 255)
INTERACTIONS_API_REVISION = "2026-05-20"
# Rough per-image estimate (USD) used for budgets: ~1120 output tokens for a 1K image at ~$30 / 1M tokens.
# Adjust with GEMINI_IMAGE_COST_USD if your model's pricing differs.
_DEFAULT_COST = 0.04
# Aspect ratios accepted by `generationConfig.imageConfig.aspectRatio`.
_RATIOS = {"1:1": 1.0, "2:3": 2 / 3, "3:2": 3 / 2, "3:4": 3 / 4, "4:3": 4 / 3, "4:5": 4 / 5, "5:4": 5 / 4,
           "9:16": 9 / 16, "16:9": 16 / 9, "21:9": 21 / 9}

TRANSPARENT_SUFFIX = (
    " Render a single isolated subject, centred, filling most of the frame, on a perfectly flat, uniform, pure "
    "magenta (#FF00FF) background. No shadows, gradients, scenery, borders or text on the background, and do not "
    "use magenta anywhere in the subject itself."
)
OPAQUE_SUFFIX = " Full-bleed artwork that fills the entire frame. No text, no borders, no watermarks."
BACKGROUND_SUFFIX = (
    " This is ONLY the empty backdrop scenery behind a game: environment and atmosphere only. Do NOT draw any "
    "gameplay elements: no bubbles, balls, orbs, gems, tiles, characters, ships, launchers, aiming lines, HUD, "
    "score, buttons or UI. Keep the centre of the frame calm and uncluttered so game pieces stay readable on top."
)


def closest_aspect_ratio(width: int, height: int) -> str:
    r = width / max(height, 1)
    return min(_RATIOS, key=lambda k: abs(_RATIOS[k] - r))


def _prompt_text(prompt: str, transparent: bool, kind: str | None = None) -> str:
    suffix = TRANSPARENT_SUFFIX if transparent else OPAQUE_SUFFIX
    if kind == "background":
        suffix += BACKGROUND_SUFFIX
    return prompt.rstrip() + suffix


def build_interactions_request(model: str, prompt: str, width: int, height: int, transparent: bool,
                               image_size: str = "1K", kind: str | None = None) -> dict[str, Any]:
    return {
        "model": model,
        "input": [{"type": "text", "text": _prompt_text(prompt, transparent, kind)}],
        "response_format": {"type": "image", "aspect_ratio": closest_aspect_ratio(width, height),
                            "image_size": image_size},
    }


def build_request(prompt: str, width: int, height: int, transparent: bool,
                  kind: str | None = None) -> dict[str, Any]:
    """Legacy generateContent request body."""
    text = _prompt_text(prompt, transparent, kind)
    return {
        "contents": [{"role": "user", "parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": closest_aspect_ratio(width, height)},
        },
    }


def _find_image_b64(node: Any) -> str | None:
    """Depth-first search for an image block in an Interactions response.

    Handles ``output_image: {data}``, ``steps[].content[] {type: "image", data}`` and similar shapes.
    """
    if isinstance(node, dict):
        out = node.get("output_image")
        if isinstance(out, dict) and isinstance(out.get("data"), str):
            return out["data"]
        if node.get("type") == "image" and isinstance(node.get("data"), str) and node["data"]:
            return node["data"]
        for v in node.values():
            found = _find_image_b64(v)
            if found:
                return found
    elif isinstance(node, list):
        for v in node:
            found = _find_image_b64(v)
            if found:
                return found
    return None


def extract_interactions_image(payload: dict[str, Any]) -> bytes:
    data = _find_image_b64(payload)
    if data:
        return base64.b64decode(data)
    err = payload.get("error") or payload.get("status") or payload.get("finish_reason")
    raise ImageGenerationError(f"Gemini interaction returned no image{f' ({err})' if err else ''}")


def extract_image(payload: dict[str, Any]) -> bytes:
    """Pull the first inline image out of a (legacy) generateContent response."""
    candidates = payload.get("candidates") or []
    if not candidates:
        block = (payload.get("promptFeedback") or {}).get("blockReason")
        raise ImageGenerationError(f"Gemini returned no candidates{f' (blocked: {block})' if block else ''}")
    for cand in candidates:
        for part in (cand.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
    reason = candidates[0].get("finishReason")
    raise ImageGenerationError(f"Gemini response contained no image (finishReason={reason})")


class GeminiImageProvider(ImageProvider):
    name = "gemini_images"
    provenance = "ai"

    def __init__(self, api_key: str, model: str = "gemini-nano-banana-2.1", base_url: str | None = None,
                 cost_per_image: float = _DEFAULT_COST, api: str = "interactions", image_size: str = "1K") -> None:
        if api not in ("interactions", "generate_content"):
            raise ValueError(f"GEMINI_IMAGE_API must be 'interactions' or 'generate_content', not {api!r}")
        self._key = api_key
        self._base = (base_url or GEMINI_BASE_URL).rstrip("/")
        self.model = model
        self.cost_per_image = cost_per_image
        self.api = api
        self.image_size = image_size

    def _post(self, url: str, body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        try:
            r = httpx.post(url, json=body, headers=headers, timeout=300)
        except httpx.HTTPError as exc:
            raise ImageGenerationError(f"Gemini connection error: {exc}") from exc
        if r.status_code >= 400:
            raise ImageGenerationError(f"Gemini API error {r.status_code}: {r.text[:400]}")
        return r.json()

    def generate(self, prompt: str, width: int, height: int, transparent: bool,
                 hints: dict[str, Any] | None = None) -> GeneratedImage:
        ratio = closest_aspect_ratio(width, height)
        if self.api == "interactions":
            body = build_interactions_request(self.model, prompt, width, height, transparent, self.image_size,
                                              kind=(hints or {}).get("kind"))
            payload = self._post(f"{self._base}/interactions", body,
                                 {"x-goog-api-key": self._key, "Api-Revision": INTERACTIONS_API_REVISION})
            raw = extract_interactions_image(payload)
        else:
            body = build_request(prompt, width, height, transparent, kind=(hints or {}).get("kind"))
            payload = self._post(f"{self._base}/models/{self.model}:generateContent", body,
                                 {"x-goog-api-key": self._key})
            raw = extract_image(payload)
        meta: dict[str, Any] = {"aspect_ratio": ratio, "api": self.api}
        if transparent:
            src = proc.load(raw).convert("RGB")
            # Sprites are used at <=256px; key at a modest working size (keying cost scales with pixels).
            limit = max(512, 2 * max(width, height))
            if max(src.size) > limit:
                src.thumbnail((limit, limit), Image.LANCZOS)
            img, removed = proc.remove_flat_background(src, key=KEY_COLOR)
            png = proc.to_png(img)
            meta["background_removed"] = round(removed, 3)
        else:
            png = proc.to_png(proc.load(raw).convert("RGB"))
        return GeneratedImage(png=png, provider=self.name, model=self.model, provenance="ai", meta=meta,
                              cost_usd=self.cost_per_image)
