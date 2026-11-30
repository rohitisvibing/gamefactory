from gameforge.agents.assets import process_asset
from gameforge.schemas.game import AssetPrompt
from gameforge.tools.images import processing as proc
from gameforge.tools.images.procedural import ProceduralImageProvider

PALETTE = {"background": "#101830", "primary": "#ff7a00", "secondary": "#3a7bd5", "accent": "#ffd400",
           "ui_panel": "#222222", "ui_text": "#ffffff"}


def test_procedural_assets_of_any_kind_pass_validation_after_processing():
    prov = ProceduralImageProvider()
    assets = [
        AssetPrompt(id="knight", kind="sprite", prompt="a knight", width=96, height=128, transparent=True, shape="tall"),
        AssetPrompt(id="coin", kind="icon", prompt="a coin", width=64, height=64, transparent=True, shape="circle"),
        AssetPrompt(id="castle_bg", kind="background", prompt="castle", width=1280, height=720, transparent=False),
        AssetPrompt(id="platform", kind="tile", prompt="stone", width=192, height=48, transparent=True, shape="wide"),
    ]
    for a in assets:
        img = prov.generate(a.prompt, a.width, a.height, a.transparent,
                            {"kind": a.kind, "palette": PALETTE, "shape": a.shape, "label": a.id, "seed": 1})
        assert img.provenance == "procedural"
        png, v, steps = process_asset(a, img)
        assert proc.load(png).size == (a.width, a.height), a.id
        assert v.ok, (a.id, v.notes)
        assert ("cover-fit" in steps) == (not a.transparent)
        assert ("circle-mask" in steps) == (a.shape == "circle")


def test_contain_subject_preserves_aspect():
    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (400, 100), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([0, 0, 399, 99], fill=(255, 0, 0, 255))
    out = proc.contain_subject(im, 128, 128)
    bbox = out.getchannel("A").getbbox()
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    assert out.size == (128, 128) and 3.5 < w / h < 4.5


def test_transparent_background_layers_stay_png(monkeypatch):
    """Regression: a transparent parallax layer of kind 'background' was saved as JPEG, losing its alpha."""
    from gameforge.agents import assets as mod

    a = AssetPrompt(id="near", kind="background", prompt="x", width=64, height=36, transparent=True, shape="wide")
    img = ProceduralImageProvider().generate("x", 64, 36, True, {"kind": "background", "palette": PALETTE, "seed": 1})
    png, _v, _s = process_asset(a, img)
    assert proc.load(png).mode == "RGBA"
    src = open(mod.__file__).read()
    assert 'a.kind == "background" and not a.transparent' in src
