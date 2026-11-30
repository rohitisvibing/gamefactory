"""Structured artifact schemas exchanged between agents.

These models are both (a) the JSON Schema handed to LLM providers for structured output and
(b) the validator applied to every artifact before it is published.

GameForge builds arbitrary 2D games: nothing here is tied to a particular genre. The game designer
produces a full design (entities, controls, rules, levels, asset list) and the gameplay engineer writes
the game's own TypeScript on top of Phaser 3 and a thin kit.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Difficulty = Literal["easy", "normal", "hard"]
AgentId = Literal[
    "spec", "architect", "designer", "art_director", "asset_gen", "gameplay", "assembly", "qa", "release",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- Product / Spec agent
class GameSpec(Strict):
    title: str
    genre: str = Field(description="The game's actual genre in plain words, e.g. 'side-scrolling platformer', "
                                   "'top-down twin-stick shooter', 'falling-block puzzle', 'turn-based tactics'")
    genre_tags: list[str] = Field(description="Short tags, e.g. ['platformer', 'action', 'pixel-art']")
    pitch: str = Field(description="One-paragraph elevator pitch")
    theme: str = Field(description="Setting/theme, e.g. 'haunted lighthouse at night'")
    tone: str
    perspective: str = Field(description="Camera/view, e.g. 'side view', 'top-down', 'isometric', 'board view'")
    core_loop: str
    player_objective: str
    mechanics: list[str] = Field(description="Every mechanic the request asks for, plus ones the genre needs")
    controls: list[str] = Field(description="Player controls, desktop and touch")
    win_condition: str
    lose_condition: str
    scoring: str
    level_count: int = Field(ge=1, le=30, description="Levels / stages / waves")
    difficulty: Difficulty
    difficulty_progression: str
    platform: Literal["web_desktop", "web_mobile", "web_responsive"]
    visual_style: str
    audio_direction: str
    must_have: list[str] = Field(description="Concrete, checkable requirements taken from the user's request")
    assumptions: list[str] = Field(description="Reasonable assumptions made for unspecified requirements")


class Feature(Strict):
    id: str
    name: str
    description: str
    priority: Literal["must", "should", "could"]
    owner_agent: AgentId


class FeatureList(Strict):
    features: list[Feature]


QACheck = Literal[
    "typecheck", "unit_tests", "boot", "assets_loaded", "menu", "start_game", "controls_respond",
    "gameplay_soak", "score_or_progress", "pause_resume", "level_complete", "victory", "game_over",
    "debug_controls", "mobile_layout", "no_console_errors", "performance", "design_conformance",
]


class AcceptanceCriterion(Strict):
    id: str
    description: str
    verification: Literal["automated_playtest", "unit_test", "static_analysis", "visual_review", "manual"]
    check: QACheck


class AcceptanceCriteria(Strict):
    criteria: list[AcceptanceCriterion]


# ---------------------------------------------------------------- Architect agent
class PlanTask(Strict):
    key: str
    agent: AgentId
    name: str
    stage: Literal["intake", "planning", "design", "assets", "development", "assembly", "qa", "release"]
    depends_on: list[str]


class ModuleSpec(Strict):
    name: str = Field(description="Source module, e.g. 'src/game/scenes/PlayScene.ts'")
    responsibility: str
    depends_on: list[str]


class ArchitectOutput(Strict):
    architecture_markdown: str = Field(description="Concise technical architecture for this specific game")
    modules: list[ModuleSpec] = Field(description="Planned source modules under src/game/")
    risks: list[str]


class ProductionPlan(Strict):
    engine: str
    modules: list[ModuleSpec]
    tasks: list[PlanTask]
    risks: list[str]


# ---------------------------------------------------------------- Game Designer agent
class ControlDesign(Strict):
    keys: list[str] = Field(description="Playwright key names used in play, e.g. ArrowLeft, ArrowRight, ArrowUp, "
                                        "Space, KeyW, KeyA, KeyS, KeyD, KeyZ, KeyX, Enter, ShiftLeft")
    pointer: Literal["none", "tap", "drag", "aim_release", "hold"]
    instructions: list[str]


class EntityDesign(Strict):
    name: str
    role: str = Field(description="player / enemy / projectile / pickup / obstacle / terrain / goal / piece / ui ...")
    behaviour: str = Field(description="Exactly how it moves/acts and interacts")
    asset_key: str = Field(description="Key of the asset used to draw it ('' if drawn with shapes/particles)")


class LevelPlan(Strict):
    index: int
    name: str
    description: str = Field(description="Layout, objective and what is new in this level")
    parameters: str = Field(description="Concrete tuning values (speeds, counts, timers, layout notes)")


class AssetSpec(Strict):
    key: str = Field(description="lowercase_snake_case texture key used in code")
    kind: Literal["sprite", "background", "tile", "ui", "icon", "effect"]
    width: int = Field(ge=8, le=2048, description="Native pixel width of the image file")
    height: int = Field(ge=8, le=2048)
    transparent: bool = Field(description="True for sprites/icons drawn over the scene; False for backgrounds")
    shape: Literal["any", "circle", "square", "wide", "tall"]
    description: str = Field(description="What it depicts and how it is used in the game")


class GameDesign(Strict):
    design_markdown: str = Field(description="Complete, readable game design document")
    width: int = Field(ge=320, le=1920, description="Logical game width in pixels")
    height: int = Field(ge=320, le=1920, description="Logical game height in pixels")
    physics: Literal["arcade", "matter", "none"]
    gravity_y: int = Field(ge=0, le=3000, description="Arcade/matter gravity (0 for top-down/puzzle games)")
    controls: ControlDesign
    entities: list[EntityDesign]
    rules: list[str]
    win_condition: str
    lose_condition: str
    scoring: list[str]
    lives: int = Field(ge=0, le=9, description="0 if the game has no lives")
    levels: list[LevelPlan]
    screens: list[str] = Field(description="Menu, HUD, pause, level complete, game over, victory, ...")
    feel: list[str] = Field(description="Juice: feedback, tweens, particles, screen shake, sounds")
    assets: list[AssetSpec]
    implementation_notes: str = Field(description="How to implement the tricky parts in Phaser 3")


# ---------------------------------------------------------------- Art Director agent
class Palette(Strict):
    background: str
    primary: str
    secondary: str
    accent: str
    ui_panel: str
    ui_text: str


class AssetPromptText(Strict):
    key: str
    prompt: str = Field(description="Image-generation prompt for exactly this asset")


class ArtDirection(Strict):
    style: str
    mood: str
    environment: str
    palette: Palette
    motifs: list[str]
    prompts: list[AssetPromptText]


class AssetPrompt(Strict):
    id: str
    kind: Literal["sprite", "background", "tile", "ui", "icon", "effect"]
    prompt: str
    width: int
    height: int
    transparent: bool
    shape: Literal["any", "circle", "square", "wide", "tall"] = "any"
    description: str = ""


class AssetPrompts(Strict):
    assets: list[AssetPrompt]


# ---------------------------------------------------------------- Gameplay engineer agent
class SourceFile(Strict):
    path: str = Field(description="Path under src/game/ (or tests/ for *.test.ts)")
    content: str = Field(description="Complete file contents ('' deletes the file in an update)")


class GameCode(Strict):
    summary: str = Field(description="What was implemented / changed")
    files: list[SourceFile]


class FilePlanItem(Strict):
    path: str = Field(description="src/game/... .ts (or tests/... .test.ts)")
    purpose: str
    depends_on: list[str] = Field(description="Paths of other planned files this file imports")
    exports: str = Field(description="Exact exported names with TypeScript signatures other files will use")


class CodePlan(Strict):
    overview: str = Field(description="How the code is organised and how the pieces interact")
    files: list[FilePlanItem]


class CodeEdit(Strict):
    path: str
    find: str = Field(description="Exact snippet copied from the current file; must occur exactly once")
    replace: str


class CodeChanges(Strict):
    summary: str = Field(description="What was changed and why")
    edits: list[CodeEdit] = Field(description="Targeted find/replace edits to existing files (preferred)")
    files: list[SourceFile] = Field(description="New files, or complete rewrites of a file ('' deletes it)")


# ---------------------------------------------------------------- QA
class VisionIssue(Strict):
    severity: Literal["blocker", "major", "minor"]
    owner: Literal["gameplay", "asset_gen"]
    title: str
    details: str
    asset_keys: list[str] = Field(description="Asset keys involved (for art problems), else []")


class VisionReview(Strict):
    matches_request: bool = Field(description="Is this recognisably the game the user asked for?")
    observed_genre: str
    summary: str
    requirement_checks: list[str] = Field(description="One line per must-have, in order: 'OK: ...' (visible), "
                                          "'CODE: ...' (not visible, but implemented in the source; name the file and "
                                          "function) or 'MISSING: ...' (neither)")
    issues: list[VisionIssue]
    quality_score: int = Field(ge=0, le=10)


class BugReportItem(Strict):
    id: str
    check: str
    severity: Literal["blocker", "major", "minor"]
    owner_agent: AgentId
    title: str
    details: str
    evidence: list[str] = Field(default_factory=list)


class BugReport(Strict):
    iteration: int
    bugs: list[BugReportItem]
