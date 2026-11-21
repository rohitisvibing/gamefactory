"""Asset Generation agent: image provider -> processing -> validation -> sprite sheet -> manifest."""

from __future__ import annotations

import zlib
from concurrent.futures import ThreadPoolExecutor

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.harness.context import AgentContext
from gameforge.schemas.game import ArtDirection, AssetPrompt, AssetPrompts
from gameforge.tools.images import processing as proc
from gameforge.tools.images.base import GeneratedImage, ImageGenerationError
from gameforge.tools.images.factory import build_image_provider

SPRITE_KINDS = {"bubble", "stone", "powerup", "shooter", "particle"}


class AssetGenAgent(BaseAgent):
    id = "asset_gen"
    name = "Asset Generator"
    description = "Generates, processes and validates visual assets"
    inputs = ["art-direction.json", "asset-prompts.json"]
    outputs = ["assets/*", "assets/bubbles.png", "asset-manifest.json"]
    uses_llm = False

    def _process(self, a: AssetPrompt, img: GeneratedImage) -> tuple[bytes, proc.ImageValidation, list[str]]:
        steps: list[str] = []
        im = proc.load(img.png).convert("RGBA")
        if a.kind in SPRITE_KINDS:
            im = proc.square_subject(im, a.width)
            steps.append("trim+square")
            if a.kind in ("bubble", "stone", "powerup"):
                im = proc.circle_mask(im)
                steps.append("circle-mask")
        else:
            im = proc.fit(im, a.width, a.height, cover=True)
            steps.append("cover-fit")
        png = proc.to_png(im)
        v = proc.validate(png, a.width, a.height, a.transparent)
        if a.kind == "background":
            png = proc.optimize_png(png)
            steps.append("optimize")
        return png, v, steps

    def run(self, ctx: AgentContext) -> AgentResult:
        art = ctx.input_json("art-direction.json", ArtDirection)
        prompts = ctx.input_json("asset-prompts.json", AssetPrompts)
        provider = build_image_provider()
        ctx.log(f"image provider: {provider.name} (provenance={provider.provenance})")
        if provider.provenance == "procedural":
            ctx.log("No image-generation credentials configured: rendering procedural sprites (labelled procedural, "
                    "not AI-generated). Set OPENAI_API_KEY / IMAGE_API_KEY to enable AI generation.", "warning")
        # In fix mode only regenerate assets mentioned in bugs (or all if unspecified).
        targets = prompts.assets
        if ctx.kind == "fix":
            wanted = {e for b in ctx.task_input.get("bugs", []) for e in b.get("evidence", []) if e.startswith("asset:")}
            if wanted:
                targets = [a for a in prompts.assets if f"asset:{a.id}" in wanted]
            ctx.log(f"fix mode: regenerating {len(targets)} asset(s)")

        palette = art.palette.model_dump()

        def gen(a: AssetPrompt) -> tuple[AssetPrompt, GeneratedImage]:
            ctx.check_cancelled()
            hints = {"kind": a.kind, "palette": palette, "motifs": art.motifs, "theme": art.environment,
                     "seed": zlib.crc32(a.id.encode()) % 10_000 + ctx.iteration,
                     "color": palette["bubble_colors"][a.color_index] if a.color_index >= 0 else None,
                     "powerup": a.id.removeprefix("powerup_")}
            last: Exception | None = None
            for attempt in range(2):
                try:
                    with ctx.tool("image_gen.generate", asset=a.id, provider=provider.name, prompt=a.prompt,
                                  width=a.width, height=a.height, transparent=a.transparent) as rec:
                        img = provider.generate(a.prompt, a.width, a.height, a.transparent, hints)
                        rec.result = {"bytes": len(img.png), "model": img.model, "provenance": img.provenance,
                                      "cost_usd": img.cost_usd}
                    return a, img
                except ImageGenerationError as exc:
                    last = exc
                    ctx.log(f"image generation failed for {a.id} (attempt {attempt + 1}): {exc}", "warning")
            raise ImageGenerationError(f"{a.id}: {last}")

        workers = 4 if provider.provenance == "ai" else 6
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(gen, targets))

        manifest_entries: dict[str, dict] = {}
        previous = ctx.optional_json("asset-manifest.json") if ctx.kind == "fix" else None
        if previous:
            manifest_entries = {e["key"]: e for e in previous.get("assets", [])}
        bubble_pngs: dict[int, bytes] = {}
        for a, img in results:
            ctx.spend_image(img.cost_usd)
            with ctx.tool("image_processing.process", asset=a.id, kind=a.kind) as rec:
                png, v, steps = self._process(a, img)
                rec.result = {"valid": v.ok, "notes": v.notes, "steps": steps, "bytes": len(png)}
            fmt = "png"
            data = png
            if a.kind == "background":
                data, fmt = proc.to_jpeg(png), "jpg"
            name = f"assets/{a.id}.{fmt}"
            art_obj = ctx.publish(name, data, type="image", provenance=img.provenance,
                                  validation_status="valid" if v.ok else "warning", validation_notes=v.notes,
                                  meta={"kind": a.kind, "width": a.width, "height": a.height, "prompt": a.prompt,
                                        "provider": img.provider, "model": img.model, "processing": steps})
            if a.kind == "bubble":
                bubble_pngs[a.color_index] = png
            manifest_entries[a.id] = {"key": a.id, "file": f"{a.id}.{fmt}", "kind": a.kind, "width": a.width,
                                      "height": a.height, "provenance": img.provenance, "artifact_id": art_obj.id,
                                      "valid": v.ok}
        if previous and not bubble_pngs.keys() >= set(range(6)):
            for e in previous.get("assets", []):
                if e["kind"] == "bubble":
                    idx = int(e["key"].split("_")[1])
                    if idx not in bubble_pngs:
                        bubble_pngs[idx] = ctx.input_bytes(f"assets/{e['file']}")
        sheet_meta = None
        if len(bubble_pngs) == 6:
            with ctx.tool("image_processing.spritesheet", frames=6, frame=128) as rec:
                sheet, atlas = proc.build_spritesheet([bubble_pngs[i] for i in range(6)], 128, 128)
                rec.result = {"bytes": len(sheet)}
            sheet_prov = "ai" if any(img.provenance == "ai" for a, img in results if a.kind == "bubble") else provider.provenance
            ctx.publish("assets/bubbles.png", sheet, type="spritesheet", provenance=sheet_prov,
                        meta={"atlas": atlas, "frames": 6})
            sheet_meta = {"key": "bubbles", "file": "bubbles.png", "kind": "spritesheet", "frameWidth": 128,
                          "frameHeight": 128, "frames": 6, "provenance": sheet_prov}
        manifest = {
            "provider": provider.name,
            "provenance": provider.provenance,
            "palette": palette,
            "font_family": art.font_family,
            "assets": list(manifest_entries.values()),
            "spritesheets": [sheet_meta] if sheet_meta else [],
        }
        invalid = [e["key"] for e in manifest["assets"] if not e["valid"]]
        ctx.publish("asset-manifest.json", manifest, type="config", provenance="computed",
                    validation_status="warning" if invalid else "valid",
                    validation_notes=[f"assets with validation warnings: {invalid}"] if invalid else [])
        return AgentResult(summary=f"Generated {len(results)} assets via {provider.name} ({provider.provenance})"
                                   + (f"; {len(invalid)} with warnings" if invalid else "") + "; 1 sprite sheet",
                           data={"provider": provider.name, "provenance": provider.provenance})
