"""AgentHarness: executes one claimed task inside the standardized environment."""

from __future__ import annotations

import logging
import traceback

from pydantic import ValidationError
from sqlalchemy import func, select

from gameforge.agents.registry import get_agent
from gameforge.db.models import Project, Setting, Task
from gameforge.db.session import session_scope
from gameforge.harness.context import (
    AgentContext,
    BudgetExceeded,
    NonRetryableError,
    TaskCancelled,
    TaskTimeout,
)
from gameforge.harness.tools import DEFAULT_PERMISSIONS, ToolPermissionError
from gameforge.orchestrator import service
from gameforge.tools.llm.base import LLMRefusal
from gameforge.tools.llm.factory import build_llm, resolve_llm_provider_name

log = logging.getLogger("gameforge.harness")


def _setting(s, key: str) -> dict:  # noqa: ANN001
    row = s.get(Setting, key)
    return dict(row.value) if row else {}


def build_context(task_id: str) -> AgentContext:
    with session_scope() as s:
        task = s.get(Task, task_id)
        assert task is not None
        project = s.get(Project, task.project_id)
        assert project is not None
        service.mark_started(s, task)
        perms = {**DEFAULT_PERMISSIONS, **_setting(s, "tool_permissions")}
        agent_models = _setting(s, "agent_models")
        budgets = {**_setting(s, "budgets"), **(project.options.get("budgets") or {})}
        project_cost = s.scalar(select(func.coalesce(func.sum(Task.cost_usd), 0.0))
                                .where(Task.project_id == project.id)) or 0.0
        agent = get_agent(task.agent)
        configured = agent_models.get(task.agent)
        llm = None
        strategy = "deterministic"
        if agent.uses_llm and resolve_llm_provider_name() != "deterministic" and configured != "deterministic":
            llm = build_llm(configured)
            strategy = "llm" if llm else "deterministic"
        ctx = AgentContext(task=task, project=project, allowed_tools=perms.get(task.agent, []), llm=llm,
                           strategy=strategy, budgets=budgets, project_cost_so_far=float(project_cost))
        s.expunge_all()
    return ctx


def execute(task_id: str) -> None:
    """Run the agent for a claimed task and hand the result to the orchestrator."""
    ctx = build_context(task_id)
    run_task(ctx)


def run_task(ctx: AgentContext) -> None:
    agent = get_agent(ctx.agent_id)
    ctx.log(f"{agent.name} started (attempt {ctx.attempt}, strategy={ctx.strategy}"
            + (f", model={ctx.usage.model}" if ctx.strategy == "llm" else "") + ")")
    error: str | None = None
    retryable = True
    output: dict | None = None
    try:
        result = agent.run(ctx)
        ctx.check_cancelled()
        output = {
            "summary": result.summary,
            "artifact_ids": ctx.published,
            "resolved_inputs": {n: {"id": a.id, "version": a.version} for n, a in ctx.resolved_inputs.items()},
            "strategy": ctx.strategy,
            "verdict": result.verdict,
            "needs_fix": result.needs_fix,
            "bugs": result.bugs,
            "bug_report_artifact_id": result.bug_report_artifact_id,
            **result.data,
        }
    except TaskCancelled as exc:
        error, retryable = str(exc), False
    except (BudgetExceeded, ToolPermissionError, NonRetryableError, LLMRefusal) as exc:
        error, retryable = f"{type(exc).__name__}: {exc}", False
    except TaskTimeout as exc:
        error = f"TaskTimeout: {exc}"
    except ValidationError as exc:
        error = f"output validation failed: {exc}"
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
        log.exception("agent %s failed", ctx.agent_id)
        ctx.log(traceback.format_exc()[-4000:], level="error")

    with session_scope() as s:
        task = s.get(Task, ctx.task_id, with_for_update=True)
        assert task is not None
        task.tokens_in += ctx.usage.input_tokens
        task.tokens_out += ctx.usage.output_tokens
        task.cost_usd += ctx.usage.cost_usd + ctx.image_cost
        task.input = {**task.input,
                      "resolved_inputs": {n: {"id": a.id, "version": a.version} for n, a in ctx.resolved_inputs.items()}}
        if task.status != "running":
            return  # reclaimed / cancelled out from under us
        if error is None and output is not None:
            ctx_summary = output["summary"]
            service.on_success(s, task, output)
        else:
            service.on_failure(s, task, error or "unknown error", retryable=retryable)
    if error is None:
        ctx.log(f"completed: {ctx_summary}")
    else:
        ctx.log(f"failed: {error[:1500]}", level="error")
