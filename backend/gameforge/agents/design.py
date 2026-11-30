"""Design-stage agents: Game Designer (full game design + asset list) and Art Director (look + asset prompts)."""

from __future__ import annotations

import re

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.harness.context import AgentContext
from gameforge.schemas.game import ArtDirection, AssetPrompt, AssetPrompts, GameDesign, GameSpec

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


def design_problems(spec: GameSpec, d: GameDesign) -> list[str]:
    problems: list[str] = []
    if len(d.levels) != spec.level_count:
        problems.append(f"levels must have exactly {spec.level_count} entries (got {len(d.levels)})")
    keys = [a.key for a in d.assets]
    if len(set(keys)) != len(keys):
        problems.append("asset keys must be unique")
    bad = [k for k in keys if not KEY_RE.match(k)]
    if bad:
        problems.append(f"asset keys must be lowercase_snake_case: {bad}")
    if not 2 <= len(d.assets) <= 16:
        problems.append(f"design 2-16 image assets (got {len(d.assets)})")
    used = {e.asset_key for e in d.entities if e.asset_key}
    unknown = sorted(used - set(keys))
    if unknown:
        problems.append(f"entities reference unknown asset keys: {unknown}")
    if not d.controls.keys and d.controls.pointer == "none":
        problems.append("the game needs at least one control (keys or pointer)")
    if spec.platform != "web_desktop" and d.controls.pointer == "none":
        problems.append("the target platform includes touch screens: pointer must not be 'none' (add touch controls)")
    return problems


class DesignerAgent(BaseAgent):
    id = "designer"
    name = "Game Designer"
    description = "Designs the complete game: rules, entities, controls, levels, screens and the asset list"
    inputs = ["game-spec.json", "architecture.md"]
    outputs = ["game-design.md", "game-design.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        self.require_llm(ctx)
        spec = ctx.input_json("game-spec.json", GameSpec)
        arch = ctx.input_bytes("architecture.md").decode()
        ctx.progress("Designing the game")
        prompt = (
            f"Specification:\n{spec.model_dump_json(indent=2)}\n\nArchitecture:\n{arch}\n\n{self.bugs_text(ctx)}\n"
            "Write the complete design for THIS game so an engineer can implement it without guessing:\n"
            "- width/height: logical resolution suited to the genre (e.g. 1280x720 landscape for platformers and "
            "shooters, 720x1280 portrait for vertical/mobile-first games, 900x900 for boards).\n"
            "- physics: 'arcade' for movement/collision games, 'none' for grid/turn/board games; gravity_y > 0 only "
            "for side-view games with gravity.\n"
            "- controls: keys are Playwright key names (ArrowLeft, ArrowRight, ArrowUp, ArrowDown, Space, Enter, KeyW, "
            "KeyA, KeyS, KeyD, KeyZ, KeyX, ShiftLeft, Digit1...). P/Escape are reserved for pause. Add pointer/touch "
            "controls that make the game playable on a phone.\n"
            "- entities: every object in the game with exact behaviour.\n"
            f"- levels: exactly {spec.level_count}, with a real difficulty ramp and concrete parameters.\n"
            "- assets: 4-12 images that make the game look like the request (player, enemies, items, terrain/tiles, "
            "background(s), UI icons). Sprites/icons transparent=true at their native size (typically 64-256 px); "
            "backgrounds transparent=false at the game resolution. Small effects (bullets, particles, simple "
            "platforms) can be drawn in code instead of images.\n"
            "- feel: concrete juice (tweens, particles, screen shake, sound effect names).\n"
            "Every must-have requirement from the spec must appear in the design."
        )
        system = self.SYSTEM_PREAMBLE + " You are the lead game designer."
        design = ctx.llm_structured(system, prompt, GameDesign, effort="medium", max_tokens=24000)
        problems = design_problems(spec, design)
        if problems:
            ctx.log(f"design needs corrections: {problems}", "warning")
            design = ctx.llm_structured(
                system, prompt + "\n\nYour previous design had these problems; fix them:\n- " + "\n- ".join(problems)
                + f"\nPrevious design:\n{design.model_dump_json()}", GameDesign, effort="medium", max_tokens=24000)
            problems = design_problems(spec, design)
            if problems:
                raise RuntimeError(f"game design invalid after correction: {problems}")
        ctx.publish("game-design.md", design.design_markdown, type="design", content_type="text/markdown; charset=utf-8")
        ctx.publish("game-design.json", design, type="design")
        return AgentResult(summary=f"{design.width}x{design.height} · {design.physics} physics · "
                                   f"{len(design.entities)} entities · {len(design.levels)} levels · "
                                   f"{len(design.assets)} assets · controls: {', '.join(design.controls.keys) or 'pointer'}")


BACKGROUND_RULE = (
    "Background prompts must describe ONLY the empty environment/scenery (no characters, items, UI, text or game "
    "pieces). Sprite prompts must describe ONE isolated subject, centred, full body, clean silhouette, readable at "
    "small size, no text, no frame, no scenery. Tiles must be seamless/tileable. Keep one consistent art style across "
    "every asset."
)


class ArtDirectorAgent(BaseAgent):
    id = "art_director"
    name = "Art Director"
    description = "Defines the visual direction and writes an image prompt for every asset in the design"
    inputs = ["game-spec.json", "game-design.json"]
    outputs = ["art-direction.json", "asset-prompts.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        self.require_llm(ctx)
        spec = ctx.input_json("game-spec.json", GameSpec)
        design = ctx.input_json("game-design.json", GameDesign)
        ctx.progress("Defining art direction")
        assets_txt = "\n".join(f"- {a.key} ({a.kind}, {a.width}x{a.height}, transparent={a.transparent}, "
                               f"shape={a.shape}): {a.description}" for a in design.assets)
        art = ctx.llm_structured(
            self.SYSTEM_PREAMBLE + " You are the art director.",
            f"Specification:\n{spec.model_dump_json(indent=2)}\n\nAssets the game needs:\n{assets_txt}\n\n"
            f"{self.bugs_text(ctx)}\nDefine the art direction (style, mood, environment, palette as hex colours, "
            f"motifs) and write one image-generation prompt per asset key (all {len(design.assets)} keys, same keys). "
            f"{BACKGROUND_RULE}",
            ArtDirection, effort="low")
        by_key = {p.key: p.prompt for p in art.prompts}
        missing = [a.key for a in design.assets if a.key not in by_key]
        if missing:
            ctx.log(f"art director omitted prompts for {missing}; deriving them from the design", "warning")
        prompts = AssetPrompts(assets=[
            AssetPrompt(id=a.key, kind=a.kind, width=a.width, height=a.height, transparent=a.transparent,
                        shape=a.shape, description=a.description,
                        prompt=(by_key.get(a.key) or f"{a.description}. {art.style}.")
                        + (f" Art style: {art.style}." if a.kind != "background" else
                           f" Art style: {art.style}. Mood: {art.mood}."))
            for a in design.assets])
        ctx.publish("art-direction.json", art, type="design")
        ctx.publish("asset-prompts.json", prompts, type="design", provenance="computed")
        return AgentResult(summary=f"{art.environment} · {art.style[:60]} · {len(prompts.assets)} asset prompts")
