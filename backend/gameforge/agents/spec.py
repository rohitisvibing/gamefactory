"""Product / Specification agent: request -> game-spec.json, feature-list.json, acceptance-criteria.json."""

from __future__ import annotations

import re

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.agents.themes import detect_theme
from gameforge.harness.context import AgentContext
from gameforge.schemas.game import (
    AcceptanceCriteria,
    AcceptanceCriterion,
    Feature,
    FeatureList,
    GameSpec,
)

GENRE_KEYWORDS = [
    ("bubble_pop", ["bubble", "puzzle bobble", "bust a move", "pop"]),
    ("brick_breaker", ["brick", "breakout", "paddle", "arkanoid"]),
    ("match_three", ["match three", "match-3", "match 3", "gem", "swap", "jewel"]),
    ("endless_runner", ["runner", "endless", "dodge"]),
    ("platformer", ["platformer", "jump", "side-scroll"]),
]


def detect_genre(text: str, explicit: str) -> str:
    if explicit and explicit != "auto":
        return explicit
    t = text.lower()
    for g, kws in GENRE_KEYWORDS:
        if any(k in t for k in kws):
            return g
    return "bubble_pop"


def deterministic_spec(project: dict) -> GameSpec:
    req = project["request"]
    text = f"{project['title']} {req} {project.get('theme', '')}"
    genre = detect_genre(text, project.get("genre", "auto"))
    theme_key, theme = detect_theme(text)
    m = re.search(r"(\d{1,2})\s*(?:levels?|stages?)", req.lower())
    opt_levels = project.get("options", {}).get("level_count")
    level_count = int(opt_levels or (m.group(1) if m else 12))
    level_count = max(3, min(60, level_count))
    t = req.lower()
    power_ups: list[str] = []
    for pid, kws in {"bomb": ["bomb", "explo"], "rainbow": ["rainbow", "wild"], "lightning": ["lightning", "laser", "zap"],
                     "fireball": ["fire", "flame"]}.items():
        if any(k in t for k in kws):
            power_ups.append(pid)
    if not power_ups and ("power" in t or "boost" in t):
        power_ups = ["bomb", "rainbow", "lightning"]
    assumptions = []
    if not m and not opt_levels:
        assumptions.append(f"No level count given; assumed {level_count} levels.")
    if not power_ups:
        assumptions.append("No power-ups requested; included a single bomb power-up for variety.")
        power_ups = ["bomb"]
    if theme_key == "default" and not project.get("theme"):
        assumptions.append("No clear theme; chose a colourful fantasy look.")
    assumptions.append("Targets modern desktop and mobile browsers with a portrait 720x1080 playfield scaled to fit.")
    assumptions.append("Audio is synthesised at runtime (WebAudio) so no audio assets are required.")
    difficulty = project.get("difficulty") or "normal"
    return GameSpec(
        title=project["title"],
        genre=genre,  # type: ignore[arg-type]
        pitch=f"{project['title']}: a {theme['label']} {genre.replace('_', ' ')} game. {req[:300]}",
        theme=project.get("theme") or theme["label"],
        theme_keywords=theme["keywords"][:6] or ["colorful", "playful"],
        tone="cheerful, satisfying, arcade-casual",
        core_loop="Aim the launcher, fire a coloured bubble, match 3+ of the same colour to pop them, drop unsupported "
                  "clusters for bonus points, clear the board before it reaches the danger line.",
        player_objective="Clear every coloured bubble on each level; finish all levels to win.",
        mechanics=["aim and shoot", "wall bounce", "match-3 popping", "floating cluster drop", "ceiling descent",
                   "next-bubble preview and swap", "combo scoring", "lives", "power-ups", "star rating"],
        power_ups=power_ups,  # type: ignore[arg-type]
        level_count=level_count,
        difficulty=difficulty,  # type: ignore[arg-type]
        difficulty_progression="More rows, more colours, faster ceiling descent and indestructible stones in later levels.",
        controls=["Mouse/touch to aim", "Click/release to fire", "Space or right-click to swap", "P / Esc to pause"],
        platform=project.get("platform") if project.get("platform") in ("web_desktop", "web_mobile", "web_responsive")
        else "web_responsive",  # type: ignore[arg-type]
        visual_style=("animated, glossy " if "animat" in t else "glossy ") + f"{theme['label']} cartoon style",
        audio_direction="Light synthesized pops, chimes for combos and a victory jingle.",
        assumptions=assumptions,
    )


def derive_features(spec: GameSpec) -> FeatureList:
    f = [
        Feature(id="F1", name="Aim & shoot", description="Pointer aiming with trajectory guide; bubbles bounce off walls",
                priority="must", owner_agent="mechanics"),
        Feature(id="F2", name="Match & pop", description="3+ same-colour clusters pop; unsupported bubbles drop",
                priority="must", owner_agent="mechanics"),
        Feature(id="F3", name="Scoring & combos", description="Points for pops/drops, combo multiplier, level clear bonus",
                priority="must", owner_agent="designer"),
        Feature(id="F4", name=f"{spec.level_count} levels", description="Progressive difficulty curve",
                priority="must", owner_agent="levels"),
        Feature(id="F5", name="Power-ups", description=", ".join(spec.power_ups), priority="should", owner_agent="mechanics"),
        Feature(id="F6", name="Themed art", description=spec.visual_style, priority="must", owner_agent="asset_gen"),
        Feature(id="F7", name="Menus, pause, game over, victory", description="Complete game flow", priority="must",
                owner_agent="assembly"),
        Feature(id="F8", name="Save progress", description="Best score and unlocked level persisted locally",
                priority="should", owner_agent="assembly"),
    ]
    return FeatureList(features=f)


def derive_acceptance(spec: GameSpec) -> AcceptanceCriteria:
    rows = [
        ("typecheck", "static_analysis", "Generated source type-checks with no errors"),
        ("unit_tests", "unit_test", "Runtime unit tests pass (grid math, matching, scoring)"),
        ("level_validation", "unit_test", f"All {spec.level_count} levels are structurally valid and winnable"),
        ("boot", "automated_playtest", "Game boots in a browser without errors"),
        ("assets_loaded", "automated_playtest", "All generated assets load"),
        ("menu_start", "automated_playtest", "Player can start a game from the main menu"),
        ("input_fires", "automated_playtest", "Pointer input aims and fires a bubble"),
        ("cluster_pop", "automated_playtest", "Matching 3+ bubbles pops them"),
        ("score_increases", "automated_playtest", "Score increases when bubbles pop"),
        ("level_complete", "automated_playtest", "A level can be cleared by playing"),
        ("level_transition", "automated_playtest", "Clearing a level advances to the next level"),
        ("pause_resume", "automated_playtest", "Game can be paused and resumed"),
        ("game_over", "automated_playtest", "Losing all lives shows the game-over screen"),
        ("victory", "automated_playtest", "Completing the final level shows the victory screen"),
        ("all_levels_load", "automated_playtest", "Every level loads and renders its layout"),
        ("no_console_errors", "automated_playtest", "No uncaught errors in the browser console"),
    ]
    return AcceptanceCriteria(criteria=[AcceptanceCriterion(id=f"AC{i + 1}", description=d, verification=v, check=c)
                                        for i, (c, v, d) in enumerate(rows)])


class SpecAgent(BaseAgent):
    id = "spec"
    name = "Product / Specification"
    description = "Interprets the request into a structured game specification"
    outputs = ["game-spec.json", "feature-list.json", "acceptance-criteria.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        p = ctx.project
        if ctx.has_llm:
            ctx.progress("Interpreting request with LLM")
            prompt = (
                f"Game request title: {p['title']}\nUser request:\n\"\"\"{p['request']}\"\"\"\n"
                f"Requested genre: {p['genre']} (auto = infer)\nRequested theme: {p['theme'] or '(none)'}\n"
                f"Requested difficulty: {p['difficulty']}\nTarget platform: {p['platform']}\n"
                f"Level count override: {p['options'].get('level_count') or '(none)'}\n\n"
                "Produce a complete game specification. Infer missing requirements and list each assumption. "
                "power_ups must be chosen from: bomb, rainbow, lightning, fireball. level_count between 3 and 60."
            )
            spec = ctx.llm_structured(self.SYSTEM_PREAMBLE + " You are the product manager.", prompt, GameSpec,
                                      effort="low")
            if p["options"].get("level_count"):
                spec.level_count = int(p["options"]["level_count"])
        else:
            ctx.progress("Parsing request with deterministic rule-based interpreter (no LLM configured)")
            spec = deterministic_spec(p)
        features = derive_features(spec)
        criteria = derive_acceptance(spec)
        ctx.publish("game-spec.json", spec, type="spec")
        ctx.publish("feature-list.json", features, type="spec", provenance="computed")
        ctx.publish("acceptance-criteria.json", criteria, type="spec", provenance="computed")
        for a in spec.assumptions:
            ctx.remember(f"assumption: {a}")
        return AgentResult(summary=f"Spec: {spec.genre.replace('_', ' ')} · {spec.theme} · {spec.level_count} levels · "
                                   f"{len(features.features)} features · {len(criteria.criteria)} acceptance criteria",
                           data={"genre": spec.genre, "level_count": spec.level_count})
