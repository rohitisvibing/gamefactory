"""Product / Specification agent: request -> game-spec.json, feature-list.json, acceptance-criteria.json."""

from __future__ import annotations

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.harness.context import AgentContext
from gameforge.schemas.game import AcceptanceCriteria, AcceptanceCriterion, Feature, FeatureList, GameSpec

# Generic, genre-independent checks every game must pass (see qa/playtest.mjs + the QA visual review).
ACCEPTANCE_ROWS = [
    ("typecheck", "static_analysis", "Game source type-checks under TypeScript strict mode"),
    ("boot", "automated_playtest", "Game boots in a browser without errors"),
    ("assets_loaded", "automated_playtest", "All generated art loads"),
    ("menu", "automated_playtest", "A main menu with a start button is shown"),
    ("start_game", "automated_playtest", "The player can start a game from the menu"),
    ("controls_respond", "automated_playtest", "The declared controls change the game state"),
    ("gameplay_soak", "automated_playtest", "30 seconds of play with the real controls runs without crashing"),
    ("score_or_progress", "automated_playtest", "Playing produces score or progress"),
    ("pause_resume", "automated_playtest", "The game can be paused and resumed"),
    ("level_complete", "automated_playtest", "Completing a level advances to the next level"),
    ("victory", "automated_playtest", "Completing the final level shows a victory screen"),
    ("game_over", "automated_playtest", "Losing shows a game-over screen with restart"),
    ("mobile_layout", "automated_playtest", "The game fits a phone screen"),
    ("no_console_errors", "automated_playtest", "No uncaught errors in the browser console"),
    ("design_conformance", "visual_review", "Screenshots show the requested game (genre, mechanics, setting, "
                                            "must-have requirements)"),
]


def derive_acceptance(spec: GameSpec) -> AcceptanceCriteria:
    rows = list(ACCEPTANCE_ROWS)
    rows += [("design_conformance", "visual_review", f"Requirement: {m}") for m in spec.must_have]
    return AcceptanceCriteria(criteria=[AcceptanceCriterion(id=f"AC{i + 1}", description=d, verification=v,  # type: ignore[arg-type]
                                                            check=c)  # type: ignore[arg-type]
                                        for i, (c, v, d) in enumerate(rows)])


def derive_features(spec: GameSpec) -> FeatureList:
    feats = [Feature(id=f"F{i + 1}", name=m[:60], description=m, priority="must", owner_agent="gameplay")
             for i, m in enumerate(spec.mechanics)]
    n = len(feats)
    feats += [
        Feature(id=f"F{n + 1}", name=f"{spec.level_count} level(s)", description=spec.difficulty_progression,
                priority="must", owner_agent="designer"),
        Feature(id=f"F{n + 2}", name="Art", description=spec.visual_style, priority="must", owner_agent="asset_gen"),
        Feature(id=f"F{n + 3}", name="Game flow", description="Menu, HUD, pause, level complete, game over, victory",
                priority="must", owner_agent="gameplay"),
    ]
    return FeatureList(features=feats)


class SpecAgent(BaseAgent):
    id = "spec"
    name = "Product / Specification"
    description = "Interprets the request into a structured game specification"
    outputs = ["game-spec.json", "feature-list.json", "acceptance-criteria.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        self.require_llm(ctx)
        p = ctx.project
        ctx.progress("Interpreting the request")
        prompt = (
            f"Game title: {p['title']}\nUser request:\n\"\"\"{p['request']}\"\"\"\n"
            f"Genre hint: {p['genre'] or 'auto'} ('auto' = infer it from the request)\n"
            f"Theme hint: {p['theme'] or '(none)'}\nDifficulty: {p['difficulty']}\nTarget platform: {p['platform']}\n"
            f"Level count override: {p['options'].get('level_count') or '(none)'}\n\n"
            "Write the specification for exactly the game this user asked for. Keep their genre, mechanics, "
            "controls, setting, characters and every explicit requirement; do not substitute a different or simpler "
            "game. Fill gaps with choices that suit the requested genre, and list each as an assumption. The game is "
            "a 2D browser game (keyboard + mouse/touch). must_have lists concrete, visually checkable requirements "
            "from the request (e.g. 'double jump', 'boss at the end of level 3', 'pixel-art knight'). level_count: "
            "the user's number if given, otherwise 3-6 (between 1 and 30)."
        )
        spec = ctx.llm_structured(self.SYSTEM_PREAMBLE + " You are the product manager.", prompt, GameSpec,
                                  effort="medium")
        if p["options"].get("level_count"):
            spec.level_count = max(1, min(30, int(p["options"]["level_count"])))
        if p.get("difficulty") in ("easy", "normal", "hard"):
            spec.difficulty = p["difficulty"]
        features = derive_features(spec)
        criteria = derive_acceptance(spec)
        ctx.publish("game-spec.json", spec, type="spec")
        ctx.publish("feature-list.json", features, type="spec", provenance="computed")
        ctx.publish("acceptance-criteria.json", criteria, type="spec", provenance="computed")
        for a in spec.assumptions:
            ctx.remember(f"assumption: {a}")
        return AgentResult(summary=f"Spec: {spec.genre} · {spec.theme} · {spec.level_count} level(s) · "
                                   f"{len(spec.must_have)} must-haves · {len(criteria.criteria)} acceptance criteria",
                           data={"genre": spec.genre, "level_count": spec.level_count})
