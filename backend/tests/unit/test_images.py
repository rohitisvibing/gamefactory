from gameforge.agents.design import asset_prompts, deterministic_art
from gameforge.agents.spec import deterministic_spec
from gameforge.tools.images import processing as proc
from gameforge.tools.images.procedural import ProceduralImageProvider


def test_procedural_assets_pass_validation_after_processing():
    spec = deterministic_spec({"title": "T", "request": "space bubble shooter with bombs", "genre": "auto", "theme": "",
                               "difficulty": "normal", "platform": "web_responsive", "options": {}})
    art = deterministic_art(spec)
    prompts = asset_prompts(spec, art)
    prov = ProceduralImageProvider()
    for a in prompts.assets:
        img = prov.generate(a.prompt, a.width, a.height, a.transparent,
                            {"kind": a.kind, "palette": art.palette.model_dump(), "motifs": art.motifs,
                             "color": art.palette.bubble_colors[a.color_index] if a.color_index >= 0 else None,
                             "powerup": a.id.removeprefix("powerup_")})
        assert img.provenance == "procedural"
        im = proc.load(img.png).convert("RGBA")
        if a.kind in ("bubble", "stone", "powerup"):
            im = proc.circle_mask(proc.square_subject(im, a.width))
        elif a.kind == "background":
            im = proc.fit(im, a.width, a.height)
        else:
            im = proc.square_subject(im, a.width)
        v = proc.validate(proc.to_png(im), a.width, a.height, a.transparent)
        if a.kind != "particle":
            assert v.ok, (a.id, v.notes)


def test_spritesheet_layout():
    prov = ProceduralImageProvider()
    frames = [prov.generate("", 64, 64, True, {"kind": "bubble", "color": c}).png for c in ("#ff0000", "#00ff00", "#0000ff")]
    sheet, atlas = proc.build_spritesheet(frames, 64, 64)
    assert proc.load(sheet).size == (192, 64)
    assert [f["x"] for f in atlas["frames"]] == [0, 64, 128]


def test_validation_flags_opaque_sprite():
    from PIL import Image

    png = proc.to_png(Image.new("RGB", (32, 32), (255, 0, 0)))
    v = proc.validate(png, 32, 32, transparent=True)
    assert not v.ok and any("alpha" in n for n in v.notes)
