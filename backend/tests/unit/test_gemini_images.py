import base64
import io

import httpx
import pytest
from PIL import Image, ImageDraw

from gameforge.config import get_settings
from gameforge.tools.images import gemini_images as gem
from gameforge.tools.images import processing as proc
from gameforge.tools.images.base import ImageGenerationError
from gameforge.tools.images.factory import build_image_provider, resolve_image_model, resolve_image_provider_name


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _sprite_on_magenta(size: int = 256) -> Image.Image:
    """A green disc with a pocket of backdrop magenta *inside* it, on a slightly off magenta backdrop."""
    img = Image.new("RGB", (size, size), (250, 4, 252))
    d = ImageDraw.Draw(img)
    d.ellipse([48, 48, size - 48, size - 48], fill=(40, 200, 90))
    d.ellipse([120, 120, 136, 136], fill=(255, 0, 255))  # enclosed: must NOT be removed
    return img


def _interaction(img: Image.Image) -> dict:
    data = base64.b64encode(_png(img)).decode()
    return {"id": "int_1", "steps": [
        {"type": "thought", "content": [{"type": "text", "text": "planning"}]},
        {"type": "model_output", "content": [{"type": "image", "data": data}]}]}


def _response(img: Image.Image) -> dict:
    data = base64.b64encode(_png(img)).decode()
    return {"candidates": [{"content": {"parts": [{"text": "here you go"},
                                                   {"inlineData": {"mimeType": "image/png", "data": data}}]},
                            "finishReason": "STOP"}]}


def test_remove_flat_background_removes_backdrop_and_key_pockets():
    out, removed = proc.remove_flat_background(_sprite_on_magenta(), key=gem.KEY_COLOR)
    assert out.mode == "RGBA"
    assert out.getpixel((2, 2))[3] == 0  # backdrop gone
    assert out.getpixel((128, 80))[3] == 255  # subject kept
    assert out.getpixel((128, 128))[3] == 0  # enclosed pocket of the exact key colour is backdrop too
    assert 0.3 < removed < 0.7


def test_remove_flat_background_uses_actual_border_colour():
    # Model ignored the magenta instruction and used white: still keyed out.
    img = Image.new("RGB", (100, 100), (255, 255, 255))
    ImageDraw.Draw(img).rectangle([30, 30, 70, 70], fill=(10, 10, 120))
    out, _ = proc.remove_flat_background(img, key=gem.KEY_COLOR)
    assert out.getpixel((5, 5))[3] == 0 and out.getpixel((50, 50))[3] == 255


def test_build_request_aspect_ratio_and_prompt():
    bg = gem.build_request("nebula", 720, 1080, transparent=False)
    assert bg["generationConfig"]["imageConfig"]["aspectRatio"] == "2:3"
    assert bg["generationConfig"]["responseModalities"] == ["IMAGE"]
    sprite = gem.build_request("orb", 128, 128, transparent=True)
    assert sprite["generationConfig"]["imageConfig"]["aspectRatio"] == "1:1"
    assert "#FF00FF" in sprite["contents"][0]["parts"][0]["text"]


def test_extract_image_errors():
    with pytest.raises(ImageGenerationError, match="blocked: SAFETY"):
        gem.extract_image({"promptFeedback": {"blockReason": "SAFETY"}})
    with pytest.raises(ImageGenerationError, match="no image"):
        gem.extract_image({"candidates": [{"content": {"parts": [{"text": "sorry"}]}, "finishReason": "STOP"}]})


def test_build_interactions_request():
    body = gem.build_interactions_request("gemini-nano-banana-2.1", "nebula", 720, 1080, transparent=False)
    assert body["model"] == "gemini-nano-banana-2.1"
    assert body["response_format"] == {"type": "image", "aspect_ratio": "2:3", "image_size": "1K"}
    assert body["input"][0]["type"] == "text"


def test_background_prompt_forbids_gameplay_elements():
    bg = gem.build_interactions_request("m", "nebula sky", 720, 1080, transparent=False, kind="background")
    text = bg["input"][0]["text"]
    assert "no bubbles" in text and "ONLY the empty backdrop" in text
    sprite = gem.build_interactions_request("m", "orb", 128, 128, transparent=True, kind="bubble")
    assert "ONLY the empty backdrop" not in sprite["input"][0]["text"]


def test_extract_interactions_image_shapes():
    img = Image.new("RGB", (8, 8), (1, 2, 3))
    assert gem.extract_interactions_image(_interaction(img)) == _png(img)
    data = base64.b64encode(_png(img)).decode()
    assert gem.extract_interactions_image({"output_image": {"data": data}}) == _png(img)
    with pytest.raises(ImageGenerationError, match="no image"):
        gem.extract_interactions_image({"steps": [{"type": "model_output", "content": [{"type": "text"}]}]})


def test_provider_default_uses_interactions_api(monkeypatch):
    calls = {}

    def fake_post(url, json, headers, timeout):
        calls.update(url=url, headers=headers, body=json)
        return httpx.Response(200, json=_interaction(_sprite_on_magenta()), request=httpx.Request("POST", url))

    monkeypatch.setattr(gem.httpx, "post", fake_post)
    p = gem.GeminiImageProvider("test-key")
    img = p.generate("a glowing orb", 128, 128, transparent=True)
    assert calls["url"] == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert calls["headers"]["x-goog-api-key"] == "test-key" and "Api-Revision" in calls["headers"]
    assert calls["body"]["model"] == "gemini-nano-banana-2.1"
    assert img.model == "gemini-nano-banana-2.1" and img.meta["api"] == "interactions"
    assert Image.open(io.BytesIO(img.png)).getpixel((1, 1))[3] == 0


def test_provider_generate_transparent_legacy(monkeypatch):
    calls = {}

    def fake_post(url, json, headers, timeout):
        calls.update(url=url, headers=headers, body=json)
        return httpx.Response(200, json=_response(_sprite_on_magenta()), request=httpx.Request("POST", url))

    monkeypatch.setattr(gem.httpx, "post", fake_post)
    p = gem.GeminiImageProvider("test-key", "gemini-2.5-flash-image", api="generate_content")
    img = p.generate("a glowing orb", 128, 128, transparent=True)
    assert calls["url"].endswith("/models/gemini-2.5-flash-image:generateContent")
    assert calls["headers"] == {"x-goog-api-key": "test-key"}
    assert img.provenance == "ai" and img.provider == "gemini_images" and img.cost_usd > 0
    decoded = Image.open(io.BytesIO(img.png))
    assert decoded.mode == "RGBA" and decoded.getpixel((1, 1))[3] == 0
    assert img.meta["background_removed"] > 0.3


def test_provider_http_error(monkeypatch):
    monkeypatch.setattr(gem.httpx, "post", lambda url, **kw: httpx.Response(
        403, text="API key not valid", request=httpx.Request("POST", url)))
    with pytest.raises(ImageGenerationError, match="403"):
        gem.GeminiImageProvider("bad").generate("x", 64, 64, transparent=False)


@pytest.fixture
def env(monkeypatch):
    # Set (not delete) so values from a developer's real .env file can't leak into the test.
    for k in ("OPENAI_API_KEY", "IMAGE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("IMAGE_PROVIDER", "auto")
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


def test_factory_resolution(env):
    env.setenv("IMAGE_PROVIDER", "auto")
    get_settings.cache_clear()
    assert resolve_image_provider_name() == "procedural"
    env.setenv("GEMINI_API_KEY", "g")
    get_settings.cache_clear()
    assert resolve_image_provider_name() == "gemini"
    assert resolve_image_model() == "gemini-nano-banana-2.1"
    assert build_image_provider().name == "gemini_images"
    env.setenv("OPENAI_API_KEY", "o")  # OpenAI wins under auto
    get_settings.cache_clear()
    assert resolve_image_provider_name() == "openai"
    env.setenv("IMAGE_PROVIDER", "gemini")  # explicit choice wins
    get_settings.cache_clear()
    assert build_image_provider().name == "gemini_images"


def test_anthropic_stream_retries_transient_errors(monkeypatch):
    from gameforge.tools.llm import anthropic_provider as ap

    p = ap.AnthropicProvider("claude-sonnet-5-5", api_key="x")
    calls = {"n": 0}

    def flaky(kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise httpx.RemoteProtocolError("peer closed connection without sending complete message body")
        return "ok"

    monkeypatch.setattr(p, "_stream_once", flaky)
    monkeypatch.setattr(ap.time, "sleep", lambda s: None)
    assert p._stream_with_retries({}) == "ok" and calls["n"] == 3


def test_enclosed_key_pockets_are_removed_but_other_enclosed_colours_kept():
    """Regression: magenta inside enclosed windows survived because only border-connected backdrop was removed."""
    img = Image.new("RGB", (200, 200), (255, 0, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, 180, 180], fill=(60, 60, 80))          # stone wall
    d.rectangle([60, 60, 100, 120], fill=(250, 5, 250))          # enclosed "window" showing the magenta backdrop
    d.rectangle([120, 60, 160, 120], fill=(200, 60, 160))        # enclosed pink paint (not the key) must stay
    out, _ = proc.remove_flat_background(img, key=gem.KEY_COLOR)
    assert out.getpixel((80, 90))[3] == 0
    assert out.getpixel((140, 90))[3] == 255 and out.getpixel((40, 40))[3] == 255
