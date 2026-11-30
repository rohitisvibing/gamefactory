import pytest

from gameforge.agents.qa import missing_requirements
from gameforge.agents.workspace import SandboxKilled, check_killed
from gameforge.schemas.game import VisionReview


def review(*lines):
    return VisionReview(matches_request=True, observed_genre="x", summary="s", requirement_checks=list(lines), issues=[],
                        quality_score=9)


def test_missing_or_unreviewed_requirements_block():
    assert missing_requirements(review("OK: a", "CODE: b"), 2) == []
    assert missing_requirements(review("OK: a", "MISSING: door"), 2) == ["MISSING: door"]
    assert missing_requirements(review("OK: a"), 2)


def test_killed_process_is_not_a_code_bug():
    with pytest.raises(SandboxKilled):
        check_killed("137", "vite build")
    check_killed("1", "vite build")
    check_killed("", "vite build")


def test_keying_handles_off_key_magenta_and_thin_purple_subjects():
    from PIL import Image, ImageDraw

    from gameforge.tools.images.processing import remove_flat_background

    im = Image.new("RGB", (256, 256), (250, 10, 250))
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 120, 216], fill=(120, 80, 40))
    d.rectangle([60, 80, 100, 180], fill=(248, 56, 248))  # enclosed, slightly off-key backdrop
    d.rectangle([180, 40, 187, 216], fill=(152, 120, 168))  # thin lavender stem
    out, _ = remove_flat_background(im, key=(255, 0, 255))
    assert out.getpixel((80, 130))[3] == 0
    assert out.getpixel((183, 130))[3] > 150  # was ~75 before; higher values bring back the pink halo
