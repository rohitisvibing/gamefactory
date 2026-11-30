"""AgentContext: the standardized execution environment handed to every agent."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from gameforge.config import get_settings
from gameforge.db.models import Artifact, Project, Task, TaskLog
from gameforge.db.session import session_scope
from gameforge.events import bus
from gameforge.harness import artifacts as store
from gameforge.harness.tools import ToolCallRecorder
from gameforge.ids import utcnow
from gameforge.tools.llm.base import LLMProvider, LLMUsage

T = TypeVar("T", bound=BaseModel)

DEFAULT_BUDGETS = {
    "max_cost_usd_per_task": 3.0,
    "max_tokens_per_task": 600_000,
    "max_llm_calls_per_task": 16,
    "max_cost_usd_per_project": 5.0,
    "max_images_per_task": 24,
}


class TaskCancelled(Exception):
    pass


class TaskTimeout(Exception):
    pass


class BudgetExceeded(Exception):
    pass


class NonRetryableError(Exception):
    """Errors where retrying the same task cannot help (invalid inputs, permission, budget)."""


class AgentContext:
    def __init__(self, *, task: Task, project: Project, allowed_tools: list[str], llm: LLMProvider | None,
                 strategy: str, budgets: dict[str, Any], project_cost_so_far: float) -> None:
        self.settings = get_settings()
        self.task_id = task.id
        self.project_id = project.id
        self.agent_id = task.agent
        self.attempt = task.attempt
        self.iteration = task.iteration
        self.kind = task.kind
        self.task_input: dict[str, Any] = dict(task.input or {})
        self.project = {
            "id": project.id, "title": project.title, "request": project.request, "genre": project.genre,
            "theme": project.theme, "difficulty": project.difficulty, "platform": project.platform,
            "options": project.options or {}, "template": project.template, "memory": project.memory or {},
            "fix_iteration": project.fix_iteration,
        }
        self.allowed_tools = set(allowed_tools)
        self._llm = llm
        self.strategy = strategy  # "llm" | "deterministic"
        self.budgets = {**DEFAULT_BUDGETS, **budgets}
        self.project_cost_so_far = project_cost_so_far
        self.usage = LLMUsage(provider=llm.name if llm else "none", model=llm.model if llm else "deterministic")
        self.images_generated = 0
        self.image_cost = 0.0
        self.resolved_inputs: dict[str, Artifact] = {}
        self.published: list[str] = []
        self.cancel_event = threading.Event()
        self.deadline = time.monotonic() + task.timeout_seconds
        self.workspace = Path(self.settings.workspace_root) / project.id
        self.workspace.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- lifecycle
    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise TaskCancelled("task cancellation requested")
        if time.monotonic() > self.deadline:
            raise TaskTimeout("task exceeded its timeout")

    # ---------------------------------------------------------------- logging / events
    def log(self, message: str, level: str = "info") -> None:
        with session_scope() as s:
            s.add(TaskLog(task_id=self.task_id, project_id=self.project_id, level=level, message=message,
                          attempt=self.attempt, ts=utcnow()))
            bus.emit(s, bus.TASK_LOG, self.project_id, {"level": level, "message": message[:500]},
                     task_id=self.task_id, agent=self.agent_id)

    def progress(self, message: str, pct: float | None = None) -> None:
        with session_scope() as s:
            s.add(TaskLog(task_id=self.task_id, project_id=self.project_id, level="info", message=message,
                          attempt=self.attempt, ts=utcnow()))
            bus.emit(s, bus.TASK_PROGRESS, self.project_id, {"message": message, "pct": pct},
                     task_id=self.task_id, agent=self.agent_id)

    def remember(self, note: str) -> None:
        """Append a project-level memory note available to all later agents."""
        with session_scope() as s:
            p = s.get(Project, self.project_id, with_for_update=True)
            if p:
                mem = dict(p.memory or {})
                mem["notes"] = [*mem.get("notes", []), {"agent": self.agent_id, "note": note}][-50:]
                p.memory = mem

    # ---------------------------------------------------------------- artifacts
    def input(self, name: str) -> Artifact:
        if name in self.resolved_inputs:
            return self.resolved_inputs[name]
        a = store.latest(self.project_id, name)
        if a is None:
            raise NonRetryableError(f"required input artifact '{name}' not found")
        self.resolved_inputs[name] = a
        return a

    def input_json(self, name: str, model: type[T] | None = None) -> Any:
        with ToolCallRecorder(self, "artifacts.read", {"name": name}) as rec:
            data = store.read_json(self.input(name))
            rec.result = {"artifact_id": self.resolved_inputs[name].id, "version": self.resolved_inputs[name].version}
        return model.model_validate(data) if model else data

    def input_bytes(self, name: str) -> bytes:
        with ToolCallRecorder(self, "artifacts.read", {"name": name}) as rec:
            a = self.input(name)
            data = store.read_bytes(a)
            rec.result = {"artifact_id": a.id, "bytes": len(data)}
        return data

    def optional_json(self, name: str) -> Any | None:
        try:
            return self.input_json(name)
        except NonRetryableError:
            return None

    def publish(self, name: str, data: Any, *, type: str, provenance: str | None = None,
                content_type: str | None = None, validation_status: str = "valid",
                validation_notes: list[str] | None = None, meta: dict[str, Any] | None = None) -> Artifact:
        with ToolCallRecorder(self, "artifacts.publish", {"name": name, "type": type}) as rec:
            a = store.publish(project_id=self.project_id, task_id=self.task_id, agent=self.agent_id, name=name,
                              data=data, type=type, provenance=provenance or self.default_provenance,
                              content_type=content_type, validation_status=validation_status,
                              validation_notes=validation_notes, meta=meta)
            rec.result = {"artifact_id": a.id, "version": a.version, "size": a.size}
        self.published.append(a.id)
        return a

    @property
    def default_provenance(self) -> str:
        return "ai" if self.strategy == "llm" else "deterministic"

    # ---------------------------------------------------------------- LLM
    @property
    def has_llm(self) -> bool:
        return self._llm is not None and self.strategy == "llm"

    def _project_spend(self) -> float:
        """Live spend from the tool-call ledger: includes parallel tasks, earlier attempts and failed calls."""
        from sqlalchemy import text

        with session_scope() as s:
            return float(s.execute(text("SELECT coalesce(sum((result->>'cost_usd')::numeric), 0) FROM tool_calls "
                                        "WHERE project_id = :p"), {"p": self.project_id}).scalar() or 0)

    def _worst_case(self, text_len: int, max_tokens: int, images: int = 0) -> float:
        from gameforge.tools.llm.base import estimate_cost

        assert self._llm
        return estimate_cost(self._llm.model, 0, max_tokens, cache_write=text_len // 3 + images * 1600)

    def _check_budget(self, reserve: float = 0.0) -> None:
        """`reserve` is the worst-case cost of the call about to be made: refuse it if it could break the cap."""
        b = self.budgets
        if self.usage.calls >= b["max_llm_calls_per_task"]:
            raise BudgetExceeded(f"LLM call budget exhausted ({b['max_llm_calls_per_task']} calls)")
        if self.usage.input_tokens + self.usage.output_tokens >= b["max_tokens_per_task"]:
            raise BudgetExceeded(f"token budget exhausted ({b['max_tokens_per_task']})")
        if self.usage.cost_usd + self.image_cost >= b["max_cost_usd_per_task"]:
            raise BudgetExceeded(f"task cost budget exhausted (${b['max_cost_usd_per_task']})")
        spent = max(self._project_spend(), self.project_cost_so_far + self.usage.cost_usd + self.image_cost)
        if spent + reserve >= b["max_cost_usd_per_project"]:
            raise BudgetExceeded(f"project cost budget exhausted (${b['max_cost_usd_per_project']})")

    def llm_structured(self, system: str, prompt: str, output: type[T], *, effort: str = "medium",
                       max_tokens: int | None = None, images: list[tuple[str, bytes]] | None = None) -> T:
        if not self.has_llm:
            raise RuntimeError("llm_structured called without an LLM provider")
        reserve = self._worst_case(len(system) + len(prompt), max_tokens or self.settings.llm_max_tokens, len(images or []))
        self._check_budget(reserve)
        assert self._llm
        with ToolCallRecorder(self, "llm.structured", {"schema": output.__name__, "model": self._llm.model,
                                                       "effort": effort, "prompt": prompt,
                                                       "images": len(images or [])}) as rec:
            rec.result = {"cost_usd": round(reserve, 5), "estimated": True}  # kept if the call fails
            result, usage = self._llm.structured(system, prompt, output, effort=effort,
                                                 max_tokens=max_tokens or self.settings.llm_max_tokens,
                                                 images=images)
            self.usage.add(usage)
            rec.result = {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                          "cost_usd": round(usage.cost_usd, 5), "notes": usage.notes}
        return result

    def llm_text(self, system: str, prompt: str, *, effort: str = "medium", max_tokens: int = 8000) -> str:
        if not self.has_llm:
            raise RuntimeError("llm_text called without an LLM provider")
        self._check_budget()
        assert self._llm
        with ToolCallRecorder(self, "llm.text", {"model": self._llm.model, "prompt": prompt}) as rec:
            text, usage = self._llm.complete_text(system, prompt, max_tokens=max_tokens, effort=effort)
            self.usage.add(usage)
            rec.result = {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                          "cost_usd": round(usage.cost_usd, 5)}
        return text

    def tool(self, name: str, **args: Any) -> ToolCallRecorder:
        """Record an arbitrary tool invocation: `with ctx.tool("code_executor.run", cmd=...) as rec: ...`"""
        return ToolCallRecorder(self, name, args)

    def spend_image(self, cost: float) -> None:
        self.images_generated += 1
        self.image_cost += cost
        if self.images_generated > self.budgets["max_images_per_task"]:
            raise BudgetExceeded("image generation budget exhausted")
        self._check_budget()
