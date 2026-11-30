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
        "You are a specialised agent inside GameForge, an autonomous game production studio that builds complete 2D "
        "browser games from a natural-language request. You receive structured artifacts from other agents and must "
        "return only the structured output requested. Make concrete decisions instead of asking questions. The game "
        "must be the game the user described (its genre, mechanics, controls, setting and every explicit "
        "requirement), not a generic template. Games are written in TypeScript on Phaser 3 with a thin helper kit "
        "(boot, asset loading, buttons, sound effects, QA bridge); all gameplay is custom per game."
    )

    @staticmethod
    def require_llm(ctx: AgentContext) -> None:
        if not ctx.has_llm:
            from gameforge.harness.context import NonRetryableError

            raise NonRetryableError(
                "GameForge generates each game with an LLM and has no template fallback. Configure a provider "
                "(ANTHROPIC_API_KEY, or OPENAI_API_KEY with an OpenAI-compatible model) and retry.")

    def run(self, ctx: AgentContext) -> AgentResult:  # pragma: no cover - interface
        raise NotImplementedError

    @staticmethod
    def bugs_text(ctx: AgentContext) -> str:
        bugs = ctx.task_input.get("bugs") or []
        if not bugs:
            return ""
        lines = [f"- [{b.get('severity')}] ({b.get('check')}) {b.get('title')}: {b.get('details')}" for b in bugs]
        return "QA reported these bugs that you own and must fix:\n" + "\n".join(lines)
