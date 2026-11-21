"""Structured artifact schemas exchanged between agents.

These models are both (a) the JSON Schema handed to LLM providers for structured output and
(b) the validator applied to every artifact before it is published.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Genre = Literal["bubble_pop", "brick_breaker", "match_three", "endless_runner", "platformer"]
Difficulty = Literal["easy", "normal", "hard"]
AgentId = Literal[
    "spec", "architect", "designer", "art_director", "level_designer",
    "mechanics", "asset_gen", "levels", "assembly", "qa", "release",
]
PowerUpId = Literal["bomb", "rainbow", "lightning", "fireball"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- Specification agent
class GameSpec(Strict):
    title: str
    genre: Genre
    pitch: str = Field(description="One-paragraph elevator pitch")
    theme: str = Field(description="Setting/theme, e.g. 'underwater coral reef'")
    theme_keywords: list[str]
    tone: str
    core_loop: str
    player_objective: str
    mechanics: list[str]
    power_ups: list[PowerUpId]
    level_count: int = Field(ge=1, le=60)
    difficulty: Difficulty
    difficulty_progression: str
    controls: list[str]
    platform: Literal["web_desktop", "web_mobile", "web_responsive"]
    visual_style: str
    audio_direction: str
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
    "typecheck", "unit_tests", "level_validation", "boot", "assets_loaded", "menu_start",
    "input_fires", "score_increases", "cluster_pop", "level_complete", "level_transition",
    "pause_resume", "game_over", "victory", "no_console_errors", "all_levels_load", "performance",
]


class AcceptanceCriterion(Strict):
    id: str
    description: str
    verification: Literal["automated_playtest", "unit_test", "static_analysis", "manual"]
    check: QACheck


class AcceptanceCriteria(Strict):
    criteria: list[AcceptanceCriterion]


# ---------------------------------------------------------------- Architect agent
class PlanTask(Strict):
    key: str = Field(description="Unique task key within the plan, e.g. 'mechanics'")
    agent: AgentId
    name: str
    stage: Literal["intake", "planning", "design", "assets", "development", "assembly", "qa", "release"]
    depends_on: list[str]


class ModuleSpec(Strict):
    name: str
    responsibility: str
    owner_agent: AgentId
    reuses: list[str] = Field(description="Runtime components reused from @gameforge/runtime")
    depends_on: list[str]


class ProductionPlan(Strict):
    template: Literal["bubble_pop", "brick_breaker", "match_three"]
    template_reason: str
    reusable_components: list[str]
    modules: list[ModuleSpec]
    tasks: list[PlanTask]
    risks: list[str]


class ArchitectOutput(Strict):
    architecture_markdown: str
    plan: ProductionPlan


# ---------------------------------------------------------------- Game designer
class ScoringRules(Strict):
    pop_points: int = Field(ge=1, le=1000)
    drop_points: int = Field(ge=0, le=2000)
    combo_step: float = Field(ge=0, le=2, description="Extra multiplier per consecutive successful shot")
    level_clear_bonus: int = Field(ge=0, le=100000)
    remaining_shot_bonus: int = Field(ge=0, le=1000)


class PowerUpDesign(Strict):
    id: PowerUpId
    name: str
    description: str
    spawn_chance: float = Field(ge=0, le=0.5)
    unlock_level: int = Field(ge=1)


class DifficultyCurve(Strict):
    start_rows: int = Field(ge=2, le=12)
    end_rows: int = Field(ge=2, le=12)
    start_colors: int = Field(ge=2, le=6)
    end_colors: int = Field(ge=2, le=6)
    start_descent_interval: int = Field(ge=3, le=30, description="Shots between ceiling descents at level 1")
    end_descent_interval: int = Field(ge=3, le=30)
    stone_ratio_end: float = Field(ge=0, le=0.25, description="Fraction of indestructible stones at final level")


class GameDesign(Strict):
    design_markdown: str
    rules: list[str]
    lives: int = Field(ge=1, le=9)
    scoring: ScoringRules
    power_ups: list[PowerUpDesign]
    difficulty_curve: DifficultyCurve
    level_names_theme: str = Field(description="Naming motif for levels")


# ---------------------------------------------------------------- Art director
class Palette(Strict):
    background_top: str
    background_bottom: str
    ui_panel: str
    ui_text: str
    accent: str
    bubble_colors: list[str] = Field(min_length=6, max_length=6, description="6 hex colors, distinct hues")
    bubble_color_names: list[str] = Field(min_length=6, max_length=6)


class AssetPrompt(Strict):
    id: str
    kind: Literal["bubble", "background", "shooter", "powerup", "stone", "particle", "logo"]
    prompt: str
    width: int
    height: int
    transparent: bool
    color_index: int = Field(default=-1, description="Bubble color index, or -1")


class ArtDirection(Strict):
    style: str
    mood: str
    environment: str
    palette: Palette
    font_family: Literal["Fredoka", "Baloo 2", "Nunito", "Press Start 2P", "Orbitron", "Quicksand"]
    animation_notes: list[str]
    motifs: list[str] = Field(description="Background motifs, e.g. ['coral', 'kelp', 'light rays']")


class AssetPrompts(Strict):
    assets: list[AssetPrompt]


# ---------------------------------------------------------------- Level designer / levels
class LevelOutline(Strict):
    index: int
    name: str
    pattern: Literal["rows", "pyramid", "checker", "diamond", "waves", "columns", "ring", "zigzag", "heart", "random"]
    rows: int = Field(ge=2, le=12)
    colors: int = Field(ge=2, le=6)
    descent_interval: int = Field(ge=3, le=30)
    stone_ratio: float = Field(ge=0, le=0.3)
    shot_limit: int = Field(ge=0, le=200, description="0 = unlimited")
    notes: str


class LevelDesign(Strict):
    progression_summary: str
    outlines: list[LevelOutline]


class Level(Strict):
    index: int
    name: str
    cols: int
    grid: list[str] = Field(description="Rows top->bottom; '0'-'5' bubble color, 'X' stone, '.' empty")
    colors: list[int]
    descent_interval: int
    shot_limit: int
    star_thresholds: list[int]


class LevelSet(Strict):
    template: str
    levels: list[Level]


# ---------------------------------------------------------------- Mechanics
class MechanicsConfig(Strict):
    template: str
    grid_cols: int = 11
    bubble_radius: int = 30
    max_rows: int = 15
    shooter_speed: float = 1500
    min_aim_angle_deg: float = 12
    snap_tolerance: float = 0.85
    min_cluster: int = 3
    lives: int = 3
    scoring: ScoringRules
    power_ups: list[PowerUpDesign]
    danger_row: int = 13
    swap_enabled: bool = True
    aim_guide_segments: int = 18
    custom_hooks: bool = False


class HooksModule(Strict):
    """LLM-authored optional extension module for the template's typed hook API."""

    summary: str
    typescript: str


# ---------------------------------------------------------------- QA
class BugReportItem(Strict):
    id: str
    check: str
    severity: Literal["blocker", "major", "minor"]
    owner_agent: AgentId
    title: str
    details: str
    evidence: list[str] = Field(default_factory=list)
    level_index: int | None = None


class BugReport(Strict):
    iteration: int
    bugs: list[BugReportItem]
