from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from gameforge.harness.context import AgentContext


@dataclass
class AgentResult:
    summary: str
    data: dict[str, Any] = field(default_factory=dict)
    needs_fix: bool = False
    bugs: list[dict[str, Any]] = field(default_factory=list)
    verdict: str | None = None
    bug_report_artifact_id: str | None = None


class BaseAgent:
    id: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str]
    inputs: ClassVar[list[str]] = []
    outputs: ClassVar[list[str]] = []
    uses_llm: ClassVar[bool] = True

    SYSTEM_PREAMBLE = (
        "You are a specialised agent inside GameForge, an autonomous game production studio. "
        "You receive structured artifacts from other agents and must return only the structured output requested. "
        "Make reasonable, concrete decisions instead of asking questions. Games are 2D browser games built on a "
        "reusable Phaser 3 runtime with templates (bubble_pop is fully supported; brick_breaker and match_three are "
        "simpler templates)."
    )

    def run(self, ctx: AgentContext) -> AgentResult:  # pragma: no cover - interface
        raise NotImplementedError

    @staticmethod
    def bugs_text(ctx: AgentContext) -> str:
        bugs = ctx.task_input.get("bugs") or []
        if not bugs:
            return ""
        lines = [f"- [{b.get('severity')}] {b.get('title')}: {b.get('details')}" for b in bugs]
        return "QA reported these bugs that you own and must fix:\n" + "\n".join(lines)
