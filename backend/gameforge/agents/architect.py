"""Game Architect agent: technical architecture for this specific game + the production plan (task DAG)."""

from __future__ import annotations

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.harness.context import AgentContext
from gameforge.orchestrator.pipeline import AGENT_STAGES, STANDARD_PRODUCTION, validate_plan
from gameforge.schemas.game import ArchitectOutput, GameSpec, PlanTask, ProductionPlan

ENGINE = "Phaser 3.90 + TypeScript + @gameforge/kit (boot, asset loading, buttons, SFX, persistence, QA bridge)"


def standard_tasks() -> list[PlanTask]:
    return [PlanTask(key=t.key, agent=t.agent, name=t.name, stage=AGENT_STAGES[t.agent],  # type: ignore[arg-type]
                     depends_on=list(t.depends_on)) for t in STANDARD_PRODUCTION]


class ArchitectAgent(BaseAgent):
    id = "architect"
    name = "Game Architect"
    description = "Designs the game's code architecture and the production plan"
    inputs = ["game-spec.json"]
    outputs = ["architecture.md", "dependency-graph.json", "production-plan.json"]

    def run(self, ctx: AgentContext) -> AgentResult:
        self.require_llm(ctx)
        spec = ctx.input_json("game-spec.json", GameSpec)
        ctx.progress("Designing the code architecture")
        out = ctx.llm_structured(
            self.SYSTEM_PREAMBLE + " You are the technical architect.",
            f"Game specification:\n{spec.model_dump_json(indent=2)}\n\nEngine: {ENGINE}.\n"
            "Plan the source code for THIS game: which Phaser scenes (boot/preload, menu, gameplay, HUD/overlay, "
            "end screens), which classes/modules (entities, level data, systems such as spawning, collision, AI, "
            "grid/board logic, camera, input), and how data flows between them. Modules live under src/game/. Prefer "
            "Phaser Arcade physics for action games and plain logic for grid/turn-based games. Keep it buildable by "
            "one engineer in ~800-1500 lines of TypeScript. architecture_markdown: concise, with a module table.",
            ArchitectOutput, effort="low")
        tasks = standard_tasks()
        errors = validate_plan([t.model_dump() for t in tasks])
        if errors:  # pragma: no cover - static graph
            raise RuntimeError(f"invalid production plan: {errors}")
        plan = ProductionPlan(engine=ENGINE, modules=out.modules, tasks=tasks, risks=out.risks)
        graph = {
            "nodes": [{"id": t.key, "agent": t.agent, "name": t.name, "stage": t.stage} for t in tasks],
            "edges": [{"from": d, "to": t.key} for t in tasks for d in t.depends_on],
        }
        ctx.publish("architecture.md", out.architecture_markdown, type="design",
                    content_type="text/markdown; charset=utf-8")
        ctx.publish("production-plan.json", plan, type="plan")
        ctx.publish("dependency-graph.json", graph, type="plan", provenance="computed")
        return AgentResult(
            summary=f"{spec.genre}: {len(out.modules)} source modules planned, {len(tasks)} production tasks",
            data={"template": spec.genre[:40], "plan_tasks": [t.model_dump() for t in tasks]},
        )
