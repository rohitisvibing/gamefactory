"""Game Architect agent: selects the template, reusable components and the production plan."""

from __future__ import annotations

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.harness.context import AgentContext
from gameforge.orchestrator.pipeline import STANDARD_PRODUCTION, validate_plan
from gameforge.schemas.game import ArchitectOutput, GameSpec, ModuleSpec, PlanTask, ProductionPlan

# Templates with a complete generation pipeline. Others fall back to the nearest supported template.
SUPPORTED_TEMPLATES = {"bubble_pop"}
FALLBACK = {"brick_breaker": "bubble_pop", "match_three": "bubble_pop", "endless_runner": "bubble_pop",
            "platformer": "bubble_pop"}

COMPONENTS = ["GameShell", "SceneFlow (Boot/Menu/Play/Pause/GameOver/Victory)", "AssetLoader", "InputController",
              "ScoreKeeper", "Lives", "LevelProgression", "SaveState", "SynthAudio", "ResponsiveScaler",
              "ParticleFX", "TestBridge (QA automation hooks)", "HexGrid", "ShotPhysics", "ClusterMatcher",
              "PowerUpSystem"]


def standard_tasks() -> list[PlanTask]:
    return [PlanTask(key=t.key, agent=t.agent, name=t.name,  # type: ignore[arg-type]
                     stage={"designer": "design", "art_director": "design", "level_designer": "design",
                            "mechanics": "development", "asset_gen": "assets", "levels": "development",
                            "assembly": "assembly", "qa": "qa", "release": "release"}[t.agent],  # type: ignore[arg-type]
                     depends_on=list(t.depends_on)) for t in STANDARD_PRODUCTION]


def deterministic_plan(spec: GameSpec) -> tuple[ProductionPlan, str]:
    template = spec.genre if spec.genre in SUPPORTED_TEMPLATES else FALLBACK.get(spec.genre, "bubble_pop")
    reason = (f"Genre '{spec.genre}' maps directly to the '{template}' template."
              if template == spec.genre else
              f"Genre '{spec.genre}' has no complete generation pipeline yet; using '{template}' which shares the most "
              "reusable components.")
    modules = [
        ModuleSpec(name="mechanics-config", responsibility="Physics, matching, scoring and power-up parameters",
                   owner_agent="mechanics", reuses=["ShotPhysics", "ClusterMatcher", "ScoreKeeper", "PowerUpSystem"],
                   depends_on=["game-design"]),
        ModuleSpec(name="hooks", responsibility="Typed gameplay extension hooks (scoring modifiers, colour picking)",
                   owner_agent="mechanics", reuses=["BubblePopHooks API"], depends_on=["mechanics-config"]),
        ModuleSpec(name="levels", responsibility="Concrete validated level grids", owner_agent="levels",
                   reuses=["HexGrid", "LevelProgression"], depends_on=["level-design", "game-design"]),
        ModuleSpec(name="assets", responsibility="Sprites, sprite sheet, background, UI art", owner_agent="asset_gen",
                   reuses=["AssetLoader"], depends_on=["art-direction"]),
        ModuleSpec(name="game-build", responsibility="Template + runtime + generated modules, Vite production build",
                   owner_agent="assembly", reuses=["GameShell", "SceneFlow", "ResponsiveScaler", "TestBridge"],
                   depends_on=["mechanics-config", "hooks", "levels", "assets"]),
    ]
    plan = ProductionPlan(template=template, template_reason=reason, reusable_components=COMPONENTS,  # type: ignore[arg-type]
                          modules=modules, tasks=standard_tasks(),
                          risks=["Generated hooks may not type-check (mitigated by sandbox type-check + fix loop)",
                                 "Image provider output may violate sprite constraints (mitigated by validation + "
                                 "masking)", "Late levels may be too hard (mitigated by bot playtest + level fixes)"])
    md = f"""# Architecture — {spec.title}

## Template
**{template}** — {reason}

## Runtime
Built on `@gameforge/runtime` (Phaser 3 + TypeScript). The template supplies scenes and the genre plugin;
agents supply *data and typed extension modules* rather than free-form code:

| Module | Owner | Reuses |
|---|---|---|
""" + "\n".join(f"| {m.name} | {m.owner_agent} | {', '.join(m.reuses)} |" for m in modules) + """

## Data flow
`game-spec.json` → design artifacts (`game-design.md`, `mechanics-config.json`, `art-direction.json`,
`level-design.json`) → production artifacts (`assets/*`, `levels.json`, `hooks.ts`) → `source/` + `build/` →
`test-report.json` → release.

## Build & isolation
Assembly copies the template and runtime into a workspace, injects generated modules, then type-checks and builds
with Vite inside an isolated sandbox container (no network, CPU/memory limits). QA runs unit tests and a Playwright
playtest in the same sandbox.
"""
    return plan, md


class ArchitectAgent(BaseAgent):
    id = "architect"
    name = "Game Architect"
    description = "Selects template & components and produces the production plan"
    inputs = ["game-spec.json"]
    outputs = ["architecture.md", "dependency-graph.json", "production-plan.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        spec = ctx.input_json("game-spec.json", GameSpec)
        plan, md = deterministic_plan(spec)
        if ctx.has_llm:
            ctx.progress("Designing architecture with LLM")
            out = ctx.llm_structured(
                self.SYSTEM_PREAMBLE + " You are the technical architect.",
                f"Game specification:\n{spec.model_dump_json(indent=2)}\n\nAvailable runtime components: {COMPONENTS}\n"
                f"Supported templates with full pipelines: {sorted(SUPPORTED_TEMPLATES)}.\n"
                f"Canonical task graph (you may rename tasks but keep keys, agents and dependencies):\n"
                f"{[t.model_dump() for t in plan.tasks]}\n"
                "Write architecture_markdown (concise, with a module table) and the production plan.",
                ArchitectOutput, effort="low")
            llm_plan = out.plan
            if llm_plan.template not in SUPPORTED_TEMPLATES:
                ctx.log(f"LLM chose unsupported template {llm_plan.template}; using {plan.template}", "warning")
                llm_plan.template = plan.template  # type: ignore[assignment]
            errors = validate_plan([t.model_dump() for t in llm_plan.tasks])
            if errors:
                ctx.log(f"LLM task graph invalid ({errors}); using canonical graph", "warning")
                llm_plan.tasks = plan.tasks
            plan, md = llm_plan, out.architecture_markdown
        graph = {
            "nodes": [{"id": t.key, "agent": t.agent, "name": t.name, "stage": t.stage} for t in plan.tasks],
            "edges": [{"from": d, "to": t.key} for t in plan.tasks for d in t.depends_on],
        }
        ctx.publish("architecture.md", md, type="design", content_type="text/markdown; charset=utf-8")
        ctx.publish("production-plan.json", plan, type="plan")
        ctx.publish("dependency-graph.json", graph, type="plan", provenance="computed")
        return AgentResult(
            summary=f"Template {plan.template}; {len(plan.tasks)} production tasks; {len(plan.modules)} modules",
            data={"template": plan.template, "plan_tasks": [t.model_dump() for t in plan.tasks]},
        )
