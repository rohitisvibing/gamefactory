"""Local image processing: resizing, alpha handling, validation, sprite sheets, optimisation."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field

from PIL import Image, ImageChops, ImageDraw, ImageFilter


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


def remove_flat_background(img: Image.Image, key: tuple[int, int, int] | None = None,
                           tolerance: int = 70, soft_range: int = 60) -> tuple[Image.Image, float]:
    """Make a flat backdrop transparent (for image models that can't output alpha).

    The backdrop colour is the median border colour (``key`` is used only as a fallback when the border is
    not uniform). Only pixels *connected to the image border* and within ``tolerance`` of that colour are
    removed, so similar colours inside the subject survive. Returns (RGBA image, fraction of pixels removed).
    """
    rgb = img.convert("RGB")
    w, h = rgb.size
    border = ([rgb.getpixel((x, 0)) for x in range(w)] + [rgb.getpixel((x, h - 1)) for x in range(w)]
              + [rgb.getpixel((0, y)) for y in range(h)] + [rgb.getpixel((w - 1, y)) for y in range(h)])
    med = tuple(sorted(c[i] for c in border)[len(border) // 2] for i in range(3))
    spread = sum(max(abs(c[i] - med[i]) for i in range(3)) <= tolerance for c in border) / len(border)
    bg = med if spread >= 0.6 or key is None else key
    # Per-pixel max channel distance to the backdrop colour.
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg))
    r, g, b = diff.split()
    dist = ImageChops.lighter(ImageChops.lighter(r, g), b)
    near = dist.point(lambda d: 255 if d <= tolerance else 0)
    # Flood-fill the near-backdrop region from every border seed: connected background becomes 128.
    for x in range(w):
        for y in (0, h - 1):
            if near.getpixel((x, y)) == 255:
                ImageDraw.floodfill(near, (x, y), 128)
    for y in range(h):
        for x in (0, w - 1):
            if near.getpixel((x, y)) == 255:
                ImageDraw.floodfill(near, (x, y), 128)
    if key is not None and max(abs(bg[i] - key[i]) for i in range(3)) <= 60:
        # We asked for this exact key colour and told the model not to use it in the subject, so enclosed
        # pockets of it (windows, gaps between limbs, holes in a frame) are backdrop too, not just the border.
        diff_key = ImageChops.difference(rgb, Image.new("RGB", rgb.size, key))
        kr, kg, kb = diff_key.split()
        pocket = ImageChops.lighter(ImageChops.lighter(kr, kg), kb).point(lambda d: 128 if d <= 80 else 0)
        near = ImageChops.lighter(near.point(lambda v: 128 if v == 128 else 0), pocket)
    hard = near.point(lambda v: 0 if v == 128 else 255)
    removed = near.histogram()[128] / (w * h)
    out = rgb.convert("RGBA")
    out.putalpha(hard)
    _decontaminate_edges(out, hard, dist, bg, tolerance, soft_range)
    out.putalpha(out.getchannel("A").filter(ImageFilter.GaussianBlur(0.6)))
    return out, removed


def _decontaminate_edges(img: Image.Image, hard: Image.Image, dist: Image.Image, bg: tuple[int, int, int],
                         tolerance: int, soft_range: int) -> None:
    """Un-mix the backdrop colour from pixels in a thin band along the cut edge (in place).

    Glows and anti-aliased edges are blends of subject and backdrop, e.g. cyan glow over magenta reads as
    purple. For each band pixel, estimate its coverage from its distance to the backdrop colour and solve
    ``observed = a * subject + (1 - a) * backdrop`` for the subject colour.
    """
    w, h = img.size
    band_px = max(2, round(min(w, h) * 0.02))
    grown = ImageChops.invert(hard)
    for _ in range(max(1, band_px // 2)):
        grown = grown.filter(ImageFilter.MaxFilter(5))
    band = ImageChops.multiply(grown, hard)  # 255 inside the subject, within band_px of the cut
    bbox = band.getbbox()
    if not bbox:
        return
    px, bpx, dpx = img.load(), band.load(), dist.load()
    br, bgc, bb = bg
    for y in range(bbox[1], bbox[3]):
        for x in range(bbox[0], bbox[2]):
            if not bpx[x, y]:
                continue
            d = dpx[x, y]
            a = (d - tolerance) / soft_range
            if a >= 1.0:
                continue
            a = max(a, 0.0)
            if a < 0.04:
                px[x, y] = (0, 0, 0, 0)
                continue
            r, g, b, _ = px[x, y]
            k = 1.0 - a
            px[x, y] = (min(255, max(0, round((r - k * br) / a))), min(255, max(0, round((g - k * bgc) / a))),
                        min(255, max(0, round((b - k * bb) / a))), round(a * 255))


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


def contain_subject(img: Image.Image, width: int, height: int, pad_ratio: float = 0.04) -> Image.Image:
    """Trim transparent margins, then scale the subject to fit inside width x height (aspect preserved), centred."""
    img = trim_transparent(img)
    pad = round(min(width, height) * pad_ratio)
    bw, bh = max(1, width - 2 * pad), max(1, height - 2 * pad)
    scale = min(bw / img.width, bh / img.height)
    img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    canvas.paste(img, ((width - img.width) // 2, (height - img.height) // 2), img)
    return canvas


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
