"""Asset Generation agent: image provider -> processing -> validation -> manifest (any asset list)."""

from __future__ import annotations

import zlib
from concurrent.futures import ThreadPoolExecutor

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.harness.context import AgentContext
from gameforge.schemas.game import ArtDirection, AssetPrompt, AssetPrompts
from gameforge.tools.images import processing as proc
from gameforge.tools.images.base import GeneratedImage, ImageGenerationError
from gameforge.tools.images.factory import build_image_provider


def process_asset(a: AssetPrompt, img: GeneratedImage) -> tuple[bytes, proc.ImageValidation, list[str]]:
    steps: list[str] = []
    im = proc.load(img.png).convert("RGBA")
    if a.transparent:
        im = proc.contain_subject(im, a.width, a.height)
        steps.append("trim+contain")
        if a.shape == "circle":
            im = proc.circle_mask(im)
            steps.append("circle-mask")
    else:
        im = proc.fit(im, a.width, a.height, cover=True)
        steps.append("cover-fit")
    png = proc.to_png(im)
    v = proc.validate(png, a.width, a.height, a.transparent)
    if not a.transparent:
        png = proc.optimize_png(png)
        steps.append("optimize")
    return png, v, steps


class AssetGenAgent(BaseAgent):
    id = "asset_gen"
    name = "Asset Generator"
    description = "Generates, processes and validates every visual asset in the design"
    inputs = ["art-direction.json", "asset-prompts.json"]
    outputs = ["assets/*", "asset-manifest.json"]
    uses_llm = False

    def run(self, ctx: AgentContext) -> AgentResult:
        art = ctx.input_json("art-direction.json", ArtDirection)
        prompts = ctx.input_json("asset-prompts.json", AssetPrompts)
        provider = build_image_provider()
        ctx.log(f"image provider: {provider.name} (provenance={provider.provenance})")
        if provider.provenance == "procedural":
            ctx.log("No image-generation credentials configured: rendering procedural placeholder art (labelled "
                    "procedural, not AI-generated). Set GEMINI_API_KEY / OPENAI_API_KEY / IMAGE_API_KEY.", "warning")
        targets = prompts.assets
        if ctx.kind == "fix":
            wanted = {e.removeprefix("asset:") for b in ctx.task_input.get("bugs", []) for e in b.get("evidence", [])
                      if e.startswith("asset:")}
            if wanted:
                targets = [a for a in prompts.assets if a.id in wanted]
            ctx.log(f"fix mode: regenerating {len(targets)} asset(s): {[a.id for a in targets]}")
        feedback = {e.removeprefix("asset:"): b.get("details", "") for b in ctx.task_input.get("bugs", [])
                    for e in b.get("evidence", []) if e.startswith("asset:")}
        palette = art.palette.model_dump()

        def gen(a: AssetPrompt) -> tuple[AssetPrompt, GeneratedImage]:
            ctx.check_cancelled()
            ctx._check_budget(0.2)  # up to 4 images are generated concurrently
            prompt = a.prompt + (f" Fix this problem from QA: {feedback[a.id]}" if a.id in feedback else "")
            hints = {"kind": a.kind, "palette": palette, "shape": a.shape, "label": a.id, "theme": art.environment,
                     "seed": zlib.crc32(a.id.encode()) % 10_000 + ctx.iteration}
            last: Exception | None = None
            for attempt in range(2):
                try:
                    with ctx.tool("image_gen.generate", asset=a.id, provider=provider.name, prompt=prompt,
                                  width=a.width, height=a.height, transparent=a.transparent) as rec:
                        img = provider.generate(prompt, a.width, a.height, a.transparent, hints)
                        rec.result = {"bytes": len(img.png), "model": img.model, "provenance": img.provenance,
                                      "cost_usd": img.cost_usd}
                    if img.provenance == "ai" and attempt == 0:
                        _, v, _ = process_asset(a, img)
                        if not v.ok:
                            ctx.log(f"{a.id} failed validation ({v.notes}); redrawing once", "warning")
                            ctx.spend_image(img.cost_usd)
                            continue
                    return a, img
                except ImageGenerationError as exc:
                    last = exc
                    ctx.log(f"image generation failed for {a.id} (attempt {attempt + 1}): {exc}", "warning")
            raise ImageGenerationError(f"{a.id}: {last}")

        with ThreadPoolExecutor(max_workers=4 if provider.provenance == "ai" else 6) as pool:
            results = list(pool.map(gen, targets))

        entries: dict[str, dict] = {}
        previous = ctx.optional_json("asset-manifest.json") if ctx.kind == "fix" else None
        if previous:
            entries = {e["key"]: e for e in previous.get("assets", [])}
        for a, img in results:
            ctx.spend_image(img.cost_usd)
            with ctx.tool("image_processing.process", asset=a.id, kind=a.kind) as rec:
                png, v, steps = process_asset(a, img)
                rec.result = {"valid": v.ok, "notes": v.notes, "steps": steps, "bytes": len(png)}
            # JPEG only for opaque backgrounds; anything with transparency (e.g. parallax layers) stays PNG.
            data, fmt = (proc.to_jpeg(png), "jpg") if a.kind == "background" and not a.transparent else (png, "png")
            art_obj = ctx.publish(f"assets/{a.id}.{fmt}", data, type="image", provenance=img.provenance,
                                  validation_status="valid" if v.ok else "warning", validation_notes=v.notes,
                                  meta={"kind": a.kind, "width": a.width, "height": a.height, "prompt": a.prompt,
                                        "provider": img.provider, "model": img.model, "processing": steps})
            entries[a.id] = {"key": a.id, "file": f"{a.id}.{fmt}", "kind": a.kind, "width": a.width,
                             "height": a.height, "description": a.description, "provenance": img.provenance,
                             "artifact_id": art_obj.id, "valid": v.ok}
        order = [a.id for a in prompts.assets]
        manifest = {"provider": provider.name, "provenance": provider.provenance, "palette": palette,
                    "assets": [entries[k] for k in order if k in entries]}
        ctx.publish("asset-manifest.json", manifest, type="config", provenance="computed")
        invalid = [e["key"] for e in manifest["assets"] if not e["valid"]]
        return AgentResult(summary=f"{len(results)} asset(s) via {provider.name} ({provider.provenance})"
                                   + (f"; {len(invalid)} with validation warnings" if invalid else ""))
