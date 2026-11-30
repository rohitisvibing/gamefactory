"""Procedural (non-AI) placeholder art built on Pillow, for any asset kind.

Used when no image-generation provider is configured. Every image it produces is labelled
provenance="procedural" so it is never presented as AI-generated artwork.
"""

from __future__ import annotations

import io
import random
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

from gameforge.tools.images.base import GeneratedImage, ImageProvider


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = (h or "#888888").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return (136, 136, 136)


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))  # type: ignore[return-value]


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


class ProceduralImageProvider(ImageProvider):
    name = "procedural"
    provenance = "procedural"
    model = "pillow-procedural-v2"

    def generate(self, prompt: str, width: int, height: int, transparent: bool,
                 hints: dict[str, Any] | None = None) -> GeneratedImage:
        h = hints or {}
        palette = h.get("palette") or {}
        rnd = random.Random(h.get("seed", 0))
        if not transparent:
            img = self._background(width, height, palette, rnd)
        else:
            img = self._sprite(width, height, palette, rnd, h.get("shape", "any"), str(h.get("label", "?")))
        return GeneratedImage(png=_png(img), provider=self.name, model=self.model, provenance="procedural",
                              meta={"kind": h.get("kind"), "renderer": "pillow"})

    def _background(self, w: int, h: int, palette: dict, rnd: random.Random) -> Image.Image:
        top = hex_rgb(palette.get("background", "#1b2140"))
        bottom = mix(top, (0, 0, 0), 0.5)
        img = Image.new("RGB", (w, h))
        d = ImageDraw.Draw(img)
        for y in range(h):
            d.line([(0, y), (w, y)], fill=mix(top, bottom, y / max(1, h - 1)))
        accent = hex_rgb(palette.get("secondary", "#3a4a8a"))
        for _ in range(12):
            r = rnd.randint(min(w, h) // 10, min(w, h) // 3)
            x, y = rnd.randint(0, w), rnd.randint(0, h)
            blob = Image.new("L", (w, h), 0)
            ImageDraw.Draw(blob).ellipse([x - r, y - r, x + r, y + r], fill=40)
            img.paste(Image.new("RGB", (w, h), accent), (0, 0), blob.filter(ImageFilter.GaussianBlur(r / 3)))
        return img

    def _sprite(self, w: int, h: int, palette: dict, rnd: random.Random, shape: str, label: str) -> Image.Image:
        colors = [palette.get(k) for k in ("primary", "secondary", "accent") if palette.get(k)] or ["#4fa3ff"]
        base = hex_rgb(colors[rnd.randrange(len(colors))])
        S = 4
        img = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        m = 3 * S
        box = [m, m, w * S - m, h * S - m]
        light, dark = mix(base, (255, 255, 255), 0.35), mix(base, (0, 0, 0), 0.45)
        if shape == "circle":
            d.ellipse(box, fill=(*base, 255), outline=(*dark, 255), width=2 * S)
            d.ellipse([box[0] + w * S * 0.18, box[1] + h * S * 0.12, box[0] + w * S * 0.45, box[1] + h * S * 0.35],
                      fill=(*light, 170))
        else:
            d.rounded_rectangle(box, radius=min(w, h) * S // 6, fill=(*base, 255), outline=(*dark, 255), width=2 * S)
            d.rounded_rectangle([box[0] + 3 * S, box[1] + 3 * S, box[2] - 3 * S, box[1] + (box[3] - box[1]) // 3],
                                radius=min(w, h) * S // 8, fill=(*light, 110))
        initial = (label[:1] or "?").upper()
        size = int(min(w, h) * S * 0.5)
        try:
            from PIL import ImageFont

            font = ImageFont.load_default(size=size)
            d.text((w * S / 2, h * S / 2), initial, fill=(255, 255, 255, 230), font=font, anchor="mm",
                   stroke_width=max(1, size // 14), stroke_fill=(*dark, 255))
        except Exception:  # noqa: BLE001 - label is decorative
            pass
        return img.resize((w, h), Image.LANCZOS)
