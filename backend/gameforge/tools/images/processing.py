"""Local image processing: resizing, alpha handling, validation, sprite sheets, optimisation."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field

from PIL import Image, ImageDraw


@dataclass
class ImageValidation:
    ok: bool
    width: int
    height: int
    has_alpha: bool
    notes: list[str] = field(default_factory=list)


def load(png: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(png))
    img.load()
    return img


def to_png(img: Image.Image, optimize: bool = True) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=optimize)
    return buf.getvalue()


def fit(img: Image.Image, width: int, height: int, cover: bool = True) -> Image.Image:
    """Resize to exactly width x height (cover-crop by default)."""
    sw, sh = img.size
    scale = max(width / sw, height / sh) if cover else min(width / sw, height / sh)
    nw, nh = max(1, round(sw * scale)), max(1, round(sh * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    left, top = (nw - width) // 2, (nh - height) // 2
    if cover:
        return img.crop((left, top, left + width, top + height))
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    canvas.paste(img, (-left if left < 0 else 0, -top if top < 0 else 0))
    return canvas


def trim_transparent(img: Image.Image, pad: int = 2) -> Image.Image:
    img = img.convert("RGBA")
    bbox = img.getchannel("A").point(lambda a: 255 if a > 16 else 0).getbbox()
    if not bbox:
        return img
    l, t, r, b = bbox
    return img.crop((max(0, l - pad), max(0, t - pad), min(img.width, r + pad), min(img.height, b + pad)))


def circle_mask(img: Image.Image) -> Image.Image:
    """Force a circular silhouette (bubble hitboxes are circles)."""
    img = img.convert("RGBA")
    S = img.size[0] * 4
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([2, 2, S - 2, S - 2], fill=255)
    mask = mask.resize(img.size, Image.LANCZOS)
    alpha = Image.composite(img.getchannel("A"), Image.new("L", img.size, 0), mask)
    img.putalpha(alpha)
    return img


def square_subject(img: Image.Image, size: int) -> Image.Image:
    """Trim transparent margins, then centre the subject on a square transparent canvas."""
    img = trim_transparent(img)
    w, h = img.size
    s = max(w, h)
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    canvas.paste(img, ((s - w) // 2, (s - h) // 2))
    return canvas.resize((size, size), Image.LANCZOS)


def validate(png: bytes, width: int, height: int, transparent: bool) -> ImageValidation:
    img = load(png)
    notes: list[str] = []
    has_alpha = img.mode in ("RGBA", "LA") or "transparency" in img.info
    ok = True
    if img.size != (width, height):
        ok = False
        notes.append(f"dimensions {img.size} != expected {(width, height)}")
    if transparent:
        if not has_alpha:
            ok = False
            notes.append("expected transparency but image has no alpha channel")
        else:
            a = img.convert("RGBA").getchannel("A")
            corners = [a.getpixel((0, 0)), a.getpixel((width - 1, 0)), a.getpixel((0, height - 1)),
                       a.getpixel((width - 1, height - 1))]
            if max(corners) > 32:
                ok = False
                notes.append("corners are not transparent")
            coverage = sum(a.histogram()[129:]) / (width * height)
            if coverage < 0.15:
                ok = False
                notes.append(f"subject coverage too low ({coverage:.0%})")
    return ImageValidation(ok=ok, width=img.size[0], height=img.size[1], has_alpha=has_alpha, notes=notes)


def build_spritesheet(frames: list[bytes], frame_w: int, frame_h: int, columns: int | None = None) -> tuple[bytes, dict]:
    cols = columns or len(frames)
    rows = math.ceil(len(frames) / cols)
    sheet = Image.new("RGBA", (cols * frame_w, rows * frame_h), (0, 0, 0, 0))
    atlas: dict = {"frameWidth": frame_w, "frameHeight": frame_h, "frames": []}
    for i, png in enumerate(frames):
        img = load(png).convert("RGBA")
        if img.size != (frame_w, frame_h):
            img = img.resize((frame_w, frame_h), Image.LANCZOS)
        x, y = (i % cols) * frame_w, (i // cols) * frame_h
        sheet.paste(img, (x, y))
        atlas["frames"].append({"index": i, "x": x, "y": y, "w": frame_w, "h": frame_h})
    return to_png(sheet), atlas


def optimize_png(png: bytes, max_colors: int | None = None) -> bytes:
    img = load(png)
    if max_colors and img.mode == "RGB":
        img = img.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT)
    return to_png(img, optimize=True)


def to_jpeg(png: bytes, quality: int = 86) -> bytes:
    img = load(png).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue()
