"""Procedural (non-AI) sprite renderer built on Pillow.

Used when no image-generation provider is configured. Every image it produces is labelled
provenance="procedural" so it is never presented as AI-generated artwork.
"""

from __future__ import annotations

import io
import math
import random
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

from gameforge.tools.images.base import GeneratedImage, ImageProvider

SS = 4  # supersampling factor


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))  # type: ignore[return-value]


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _sphere(size: int, color: tuple[int, int, int], gloss: bool = True) -> Image.Image:
    S = size * SS
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    cx, cy, r = S / 2, S / 2, S / 2 - 2 * SS
    hx, hy = cx - r * 0.35, cy - r * 0.4
    light = mix(color, (255, 255, 255), 0.55)
    dark = mix(color, (0, 0, 0), 0.45)
    px = img.load()
    for y in range(S):
        for x in range(S):
            d = math.hypot(x - cx, y - cy)
            if d > r:
                continue
            t = min(1.0, math.hypot(x - hx, y - hy) / (r * 1.55))
            c = mix(light, color, min(1, t * 1.6)) if t < 0.62 else mix(color, dark, (t - 0.62) / 0.38)
            edge = max(0.0, min(1.0, (r - d) / (1.5 * SS)))
            px[x, y] = (*c, int(255 * edge))
    d = ImageDraw.Draw(img)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*mix(color, (0, 0, 0), 0.55), 200), width=int(1.5 * SS))
    if gloss:
        hl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hl)
        hd.ellipse([cx - r * 0.62, cy - r * 0.72, cx - r * 0.02, cy - r * 0.32], fill=(255, 255, 255, 150))
        hd.ellipse([cx + r * 0.35, cy + r * 0.38, cx + r * 0.55, cy + r * 0.55], fill=(255, 255, 255, 70))
        hl = hl.filter(ImageFilter.GaussianBlur(SS * 1.5))
        img = Image.alpha_composite(img, hl)
    return img.resize((size, size), Image.LANCZOS)


class ProceduralImageProvider(ImageProvider):
    name = "procedural"
    provenance = "procedural"
    model = "pillow-procedural-v1"

    def generate(self, prompt: str, width: int, height: int, transparent: bool,
                 hints: dict[str, Any] | None = None) -> GeneratedImage:
        h = hints or {}
        kind = h.get("kind", "bubble")
        palette = h.get("palette", {})
        seed = h.get("seed", 7)
        fn = {
            "bubble": self._bubble, "background": self._background, "shooter": self._shooter,
            "powerup": self._powerup, "stone": self._stone, "particle": self._particle, "logo": self._particle,
        }[kind]
        img = fn(width, height, h, palette, random.Random(seed))
        return GeneratedImage(png=_png(img), provider=self.name, model=self.model, provenance="procedural",
                              meta={"kind": kind, "renderer": "pillow"})

    # ------------------------------------------------------------------ renderers
    def _bubble(self, w, h, hints, palette, rnd):  # noqa: ANN001
        color = hex_rgb(hints.get("color", "#3fa9f5"))
        return _sphere(min(w, h), color)

    def _stone(self, w, h, hints, palette, rnd):  # noqa: ANN001
        img = _sphere(min(w, h), (122, 118, 128), gloss=False)
        d = ImageDraw.Draw(img)
        s = img.size[0]
        for _ in range(4):
            x0, y0 = rnd.uniform(0.3, 0.7) * s, rnd.uniform(0.3, 0.7) * s
            pts = [(x0, y0)]
            for _ in range(3):
                x0 += rnd.uniform(-0.15, 0.15) * s
                y0 += rnd.uniform(-0.15, 0.15) * s
                pts.append((x0, y0))
            d.line(pts, fill=(60, 58, 66, 220), width=max(2, s // 40))
        return img

    def _particle(self, w, h, hints, palette, rnd):  # noqa: ANN001
        S = min(w, h)
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse([S * 0.2, S * 0.2, S * 0.8, S * 0.8], fill=(255, 255, 255, 255))
        return img.filter(ImageFilter.GaussianBlur(S * 0.08))

    def _shooter(self, w, h, hints, palette, rnd):  # noqa: ANN001
        S = min(w, h) * SS
        accent = hex_rgb(palette.get("accent", "#ffb703"))
        panel = hex_rgb(palette.get("ui_panel", "#1d3557"))
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        cx = S / 2
        # barrel (points up)
        d.rounded_rectangle([cx - S * 0.11, S * 0.08, cx + S * 0.11, S * 0.62], radius=S * 0.05,
                            fill=(*mix(accent, (0, 0, 0), 0.15), 255), outline=(*mix(accent, (0, 0, 0), 0.5), 255),
                            width=SS * 3)
        d.rectangle([cx - S * 0.13, S * 0.08, cx + S * 0.13, S * 0.15], fill=(*mix(accent, (255, 255, 255), 0.3), 255))
        # base
        d.ellipse([cx - S * 0.3, S * 0.45, cx + S * 0.3, S * 0.95], fill=(*panel, 255),
                  outline=(*mix(panel, (255, 255, 255), 0.4), 255), width=SS * 4)
        d.ellipse([cx - S * 0.14, S * 0.56, cx + S * 0.14, S * 0.84], fill=(*accent, 255))
        return img.resize((min(w, h), min(w, h)), Image.LANCZOS)

    def _powerup(self, w, h, hints, palette, rnd):  # noqa: ANN001
        pid = hints.get("powerup", "bomb")
        size = min(w, h)
        if pid == "bomb":
            img = _sphere(size, (40, 40, 52))
            d = ImageDraw.Draw(img)
            d.line([(size * 0.62, size * 0.2), (size * 0.78, size * 0.06)], fill=(200, 160, 90, 255), width=max(3, size // 20))
            d.ellipse([size * 0.72, size * 0.0, size * 0.9, size * 0.14], fill=(255, 200, 40, 255))
        elif pid == "rainbow":
            S = size * SS
            img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            cols = [(239, 71, 111), (255, 159, 28), (255, 209, 102), (6, 214, 160), (17, 138, 178), (131, 56, 236)]
            for i, c in enumerate(cols):
                d.pieslice([2 * SS, 2 * SS, S - 2 * SS, S - 2 * SS], i * 60 - 90, (i + 1) * 60 - 90, fill=(*c, 255))
            img = img.resize((size, size), Image.LANCZOS)
            gloss = _sphere(size, (255, 255, 255))
            gloss.putalpha(gloss.getchannel("A").point(lambda a: int(a * 0.35)))
            img = Image.alpha_composite(img, gloss)
        elif pid == "fireball":
            img = _sphere(size, (255, 110, 30))
            d = ImageDraw.Draw(img)
            d.ellipse([size * 0.3, size * 0.3, size * 0.7, size * 0.7], fill=(255, 230, 120, 200))
        else:  # lightning
            img = _sphere(size, (70, 90, 200))
            d = ImageDraw.Draw(img)
            pts = [(0.55, 0.12), (0.32, 0.55), (0.5, 0.55), (0.4, 0.9), (0.7, 0.42), (0.52, 0.42), (0.62, 0.12)]
            d.polygon([(x * size, y * size) for x, y in pts], fill=(255, 236, 90, 255), outline=(120, 90, 0, 255))
        return img

    def _background(self, w, h, hints, palette, rnd):  # noqa: ANN001
        top = hex_rgb(palette.get("background_top", "#0b3d91"))
        bottom = hex_rgb(palette.get("background_bottom", "#021024"))
        img = Image.new("RGBA", (w, h))
        d = ImageDraw.Draw(img)
        for y in range(h):
            d.line([(0, y), (w, y)], fill=(*mix(top, bottom, y / h), 255))
        motifs = " ".join(hints.get("motifs", [])).lower() + " " + hints.get("theme", "").lower()
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        if any(k in motifs for k in ("water", "ocean", "sea", "reef", "coral", "kelp", "aqua")):
            for i in range(6):  # light rays
                x = rnd.uniform(0, w)
                ld.polygon([(x, 0), (x + w * 0.08, 0), (x + w * 0.25, h), (x + w * 0.05, h)], fill=(255, 255, 255, 18))
            for _ in range(40):  # ambient bubbles
                r = rnd.uniform(3, 16)
                x, y = rnd.uniform(0, w), rnd.uniform(0, h)
                ld.ellipse([x - r, y - r, x + r, y + r], outline=(255, 255, 255, 70), width=2)
            for i in range(9):  # kelp
                x0 = rnd.uniform(0, w)
                hgt = rnd.uniform(0.15, 0.35) * h
                col = mix(hex_rgb(palette.get("accent", "#2a9d8f")), (0, 60, 30), 0.5)
                pts = [(x0 + math.sin(t / 6) * 14, h - t * hgt / 40) for t in range(41)]
                ld.line(pts, fill=(*col, 150), width=int(rnd.uniform(8, 16)))
            for i in range(14):  # coral mounds
                x = rnd.uniform(0, w)
                r = rnd.uniform(20, 60)
                ld.ellipse([x - r, h - r * 0.6, x + r, h + r], fill=(*mix(hex_rgb(palette.get('accent', '#ff6b6b')), (0, 0, 0), 0.4), 160))
        elif any(k in motifs for k in ("space", "star", "galaxy", "cosmic", "nebula")):
            for _ in range(260):
                x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.choice([0.8, 1.2, 1.8, 2.5])
                ld.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(90, 255)))
            for _ in range(4):
                x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(80, 200)
                ld.ellipse([x - r, y - r, x + r, y + r], fill=(*hex_rgb(palette.get("accent", "#9d4edd")), 28))
        elif any(k in motifs for k in ("forest", "jungle", "garden", "meadow", "leaf", "nature")):
            for i in range(3):
                col = mix(bottom, (20, 80, 40), 0.3 + i * 0.2)
                base = h * (0.7 + i * 0.1)
                pts = [(x, base - math.sin(x / (90 + i * 30) + i) * 40) for x in range(0, w + 10, 10)]
                ld.polygon(pts + [(w, h), (0, h)], fill=(*col, 200))
        else:
            for _ in range(30):  # bokeh
                x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(20, 90)
                ld.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 14))
        layer = layer.filter(ImageFilter.GaussianBlur(1.2))
        return Image.alpha_composite(img, layer).convert("RGB")
