"""Design-stage agents: Game Designer, Art Director, Level Designer."""

from __future__ import annotations

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.agents.themes import DEFAULT_THEME, detect_theme
from gameforge.harness.context import AgentContext
from gameforge.schemas.game import (
    ArtDirection,
    AssetPrompt,
    AssetPrompts,
    DifficultyCurve,
    GameDesign,
    GameSpec,
    LevelDesign,
    LevelOutline,
    Palette,
    PowerUpDesign,
    ScoringRules,
)

POWERUP_TEXT = {
    "bomb": ("Depth Charge", "Explodes on impact, popping every bubble within two cells."),
    "rainbow": ("Prism Bubble", "Matches any colour it touches and pops the largest adjacent cluster."),
    "lightning": ("Lightning Bolt", "Clears the entire row it lands in."),
    "fireball": ("Fireball", "Burns straight through bubbles in its path without bouncing."),
}

CURVES = {
    "easy": DifficultyCurve(start_rows=3, end_rows=8, start_colors=3, end_colors=5, start_descent_interval=14,
                            end_descent_interval=8, stone_ratio_end=0.05),
    "normal": DifficultyCurve(start_rows=4, end_rows=10, start_colors=3, end_colors=6, start_descent_interval=12,
                              end_descent_interval=6, stone_ratio_end=0.1),
    "hard": DifficultyCurve(start_rows=5, end_rows=11, start_colors=4, end_colors=6, start_descent_interval=10,
                            end_descent_interval=5, stone_ratio_end=0.15),
}


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


# ====================================================================== Game Designer
def deterministic_design(spec: GameSpec) -> GameDesign:
    curve = CURVES[spec.difficulty]
    lives = {"easy": 5, "normal": 3, "hard": 2}[spec.difficulty]
    n = spec.level_count
    pus = []
    for i, pid in enumerate(spec.power_ups):
        name, desc = POWERUP_TEXT[pid]
        pus.append(PowerUpDesign(id=pid, name=name, description=desc, spawn_chance=0.06,
                                 unlock_level=min(n, 2 + i * max(1, n // 6))))
    scoring = ScoringRules(pop_points=10, drop_points=20, combo_step=0.25, level_clear_bonus=500,
                           remaining_shot_bonus=25)
    md = f"""# Game Design — {spec.title}

## Core loop
{spec.core_loop}

## Rules
- Bubbles snap into a hexagonal grid; 3+ connected bubbles of the same colour pop.
- Bubbles no longer connected to the ceiling fall and score drop points.
- Every *descent interval* shots without a pop, the ceiling pushes the board down one row.
- If any bubble crosses the danger line you lose a life and the level restarts. {lives} lives per run.
- Clear every coloured bubble to complete the level. Stones are indestructible but fall when unsupported.

## Scoring
| Event | Points |
|---|---|
| Popped bubble | {scoring.pop_points} × combo multiplier |
| Dropped bubble | {scoring.drop_points} × combo multiplier |
| Combo | +{scoring.combo_step:.2f}× per consecutive popping shot |
| Level clear | {scoring.level_clear_bonus} + {scoring.remaining_shot_bonus} per unused shot |

## Power-ups
""" + "\n".join(f"- **{p.name}** ({p.id}) — {p.description} Unlocks at level {p.unlock_level}." for p in pus) + f"""

## Difficulty curve
Rows {curve.start_rows}→{curve.end_rows}, colours {curve.start_colors}→{curve.end_colors}, ceiling descent every
{curve.start_descent_interval}→{curve.end_descent_interval} shots, stones up to {curve.stone_ratio_end:.0%} in the
final levels across {n} levels.
"""
    return GameDesign(design_markdown=md, rules=[
        "Match 3+ same-coloured bubbles to pop them", "Unsupported bubbles drop for bonus points",
        "Ceiling descends after a number of shots", "Crossing the danger line costs a life",
        "Clear all coloured bubbles to win the level"],
        lives=lives, scoring=scoring, power_ups=pus, difficulty_curve=curve,
        level_names_theme=spec.theme)


class DesignerAgent(BaseAgent):
    id = "designer"
    name = "Game Designer"
    description = "Designs rules, scoring, power-ups and the difficulty curve"
    inputs = ["game-spec.json"]
    outputs = ["game-design.md", "game-design.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        spec = ctx.input_json("game-spec.json", GameSpec)
        base = deterministic_design(spec)
        if ctx.has_llm:
            ctx.progress("Designing gameplay with LLM")
            design = ctx.llm_structured(
                self.SYSTEM_PREAMBLE + " You are the lead game designer for a bubble-shooter.",
                f"Specification:\n{spec.model_dump_json(indent=2)}\n\nA sensible baseline design:\n"
                f"{base.model_dump_json(indent=2)}\n\n{self.bugs_text(ctx)}\n"
                "Improve on the baseline to fit the request's theme and difficulty. Keep power_ups limited to the "
                "spec's power-ups. design_markdown should be a complete, readable design document.",
                GameDesign, effort="medium")
        else:
            design = base
        ctx.publish("game-design.md", design.design_markdown, type="design", content_type="text/markdown; charset=utf-8")
        ctx.publish("game-design.json", design, type="design")
        return AgentResult(summary=f"{len(design.rules)} rules, {len(design.power_ups)} power-ups, {design.lives} lives")


# ====================================================================== Art Director
def deterministic_art(spec: GameSpec) -> ArtDirection:
    _, theme = detect_theme(f"{spec.theme} {' '.join(spec.theme_keywords)} {spec.pitch}")
    theme = theme or DEFAULT_THEME
    return ArtDirection(
        style=spec.visual_style, mood=spec.tone, environment=theme["label"],
        palette=Palette(**theme["palette"]), font_family=theme["font"],
        animation_notes=["Bubbles wobble gently while idle", "Pops burst into particles and scale out",
                         "Dropped bubbles fall with gravity and fade", "Launcher recoils on fire",
                         "Score popups float upward", "Ceiling descent eases down with a camera shake"],
        motifs=theme["motifs"],
    )


def asset_prompts(spec: GameSpec, art: ArtDirection) -> AssetPrompts:
    style = f"{art.style}, {art.mood} mood, {art.environment} setting"
    assets = []
    for i, (hexc, name) in enumerate(zip(art.palette.bubble_colors, art.palette.bubble_color_names, strict=False)):
        assets.append(AssetPrompt(
            id=f"bubble_{i}", kind="bubble", width=128, height=128, transparent=True, color_index=i,
            prompt=(f"A single glossy round {name} ({hexc}) bubble orb for a casual mobile game, {style}. Perfect circle, "
                    "centred, filling the frame, soft specular highlight top-left, subtle themed inner detail, clean "
                    "edges, isolated on a fully transparent background, no text, no shadow.")))
    assets.append(AssetPrompt(id="background", kind="background", width=720, height=1080, transparent=False,
                              prompt=(f"Portrait game background for a bubble shooter, {style}. Motifs: "
                                      f"{', '.join(art.motifs)}. Calm composition, darker near the bottom, no characters "
                                      "in the upper two thirds, no text, no UI.")))
    assets.append(AssetPrompt(id="shooter", kind="shooter", width=256, height=256, transparent=True,
                              prompt=(f"A cute bubble launcher cannon seen from the front, barrel pointing straight up, "
                                      f"{style}, accent colour {art.palette.accent}, centred, isolated on a transparent "
                                      "background, no text.")))
    assets.append(AssetPrompt(id="stone", kind="stone", width=128, height=128, transparent=True,
                              prompt=f"A round cracked grey stone orb game sprite, {style}, perfect circle, transparent "
                                     "background, no text."))
    for pid in spec.power_ups:
        label = POWERUP_TEXT[pid][0]
        assets.append(AssetPrompt(id=f"powerup_{pid}", kind="powerup", width=128, height=128, transparent=True,
                                  prompt=f"Round power-up orb icon '{label}' ({pid}) for a bubble shooter, {style}, "
                                         "glowing, perfect circle, centred, transparent background, no text."))
    assets.append(AssetPrompt(id="particle", kind="particle", width=32, height=32, transparent=True,
                              prompt="Small soft white glowing particle dot, transparent background."))
    return AssetPrompts(assets=assets)


class ArtDirectorAgent(BaseAgent):
    id = "art_director"
    name = "Art Director"
    description = "Defines visual direction, palette and asset prompts"
    inputs = ["game-spec.json"]
    outputs = ["art-direction.json", "asset-prompts.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        spec = ctx.input_json("game-spec.json", GameSpec)
        art = deterministic_art(spec)
        if ctx.has_llm:
            ctx.progress("Defining art direction with LLM")
            art = ctx.llm_structured(
                self.SYSTEM_PREAMBLE + " You are the art director.",
                f"Specification:\n{spec.model_dump_json(indent=2)}\n\nBaseline art direction:\n"
                f"{art.model_dump_json(indent=2)}\n\n{self.bugs_text(ctx)}\n"
                "Refine the art direction for this game. bubble_colors must be 6 clearly distinguishable hex colours "
                "(also for colour-blind players: vary lightness), each with a short evocative name.",
                ArtDirection, effort="low")
        prompts = asset_prompts(spec, art)
        ctx.publish("art-direction.json", art, type="design")
        ctx.publish("asset-prompts.json", prompts, type="design", provenance="computed")
        return AgentResult(summary=f"{art.environment} · font {art.font_family} · {len(prompts.assets)} asset prompts")


# ====================================================================== Level Designer
PATTERNS = ["rows", "pyramid", "checker", "waves", "diamond", "columns", "zigzag", "ring", "heart", "random"]


def deterministic_level_design(spec: GameSpec, curve: DifficultyCurve | None = None) -> LevelDesign:
    curve = curve or CURVES[spec.difficulty]
    _, theme = detect_theme(f"{spec.theme} {' '.join(spec.theme_keywords)}")
    names = (theme or DEFAULT_THEME)["level_names"]
    n = spec.level_count
    outlines = []
    for i in range(n):
        t = i / max(1, n - 1)
        # gentle start: level 1 is a tutorial
        rows = 3 if i == 0 else round(lerp(curve.start_rows, curve.end_rows, t))
        colors = 3 if i == 0 else round(lerp(curve.start_colors, curve.end_colors, t))
        descent = round(lerp(curve.start_descent_interval, curve.end_descent_interval, t))
        stones = 0.0 if i < max(2, n // 4) else round(lerp(0, curve.stone_ratio_end, t), 3)
        name = names[i % len(names)] + (f" {i // len(names) + 1}" if i >= len(names) else "")
        outlines.append(LevelOutline(index=i, name=name, pattern=PATTERNS[i % len(PATTERNS)] if i else "rows",  # type: ignore[arg-type]
                                     rows=rows, colors=colors, descent_interval=descent, stone_ratio=stones,
                                     shot_limit=0, notes="Tutorial level" if i == 0 else ""))
    return LevelDesign(progression_summary=(f"{n} levels: rows {outlines[0].rows}→{outlines[-1].rows}, colours "
                                            f"{outlines[0].colors}→{outlines[-1].colors}, descent every "
                                            f"{outlines[0].descent_interval}→{outlines[-1].descent_interval} shots."),
                       outlines=outlines)


class LevelDesignerAgent(BaseAgent):
    id = "level_designer"
    name = "Level Designer"
    description = "Designs the level progression (patterns, colours, pressure)"
    inputs = ["game-spec.json"]
    outputs = ["level-design.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        spec = ctx.input_json("game-spec.json", GameSpec)
        base = deterministic_level_design(spec)
        design = base
        if ctx.has_llm:
            ctx.progress("Designing level progression with LLM")
            design = ctx.llm_structured(
                self.SYSTEM_PREAMBLE + " You are the level designer.",
                f"Specification:\n{spec.model_dump_json(indent=2)}\n\nBaseline progression:\n"
                f"{base.model_dump_json(indent=2)}\n\n{self.bugs_text(ctx)}\n"
                f"Produce exactly {spec.level_count} outlines (index 0..{spec.level_count - 1}) with themed names and a "
                "smooth, fair difficulty ramp. Level 0 must be an easy tutorial (rows<=4, colors<=3).",
                LevelDesign, effort="medium")
            if len(design.outlines) != spec.level_count:
                ctx.log(f"LLM returned {len(design.outlines)} outlines; using baseline", "warning")
                design = base
        ctx.publish("level-design.json", design, type="design")
        return AgentResult(summary=design.progression_summary)
