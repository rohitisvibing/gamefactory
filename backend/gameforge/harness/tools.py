"""Tool registry with role-based permissions. Every invocation is recorded as a ToolCall."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from gameforge.db.models import ToolCall
from gameforge.db.session import session_scope
from gameforge.events import bus
from gameforge.ids import new_id, utcnow

if TYPE_CHECKING:
    from gameforge.harness.context import AgentContext

TOOL_REGISTRY: dict[str, str] = {
    "llm": "LLM provider - reasoning, structured generation, code generation",
    "image_gen": "Image generation provider (AI or procedural renderer)",
    "image_processing": "Resize, crop, mask, validate, sprite sheets, optimise",
    "filesystem": "Read/write files inside the task workspace",
    "artifacts": "Read and publish versioned artifacts",
    "code_executor": "Run builds and scripts in the isolated sandbox",
    "test_runner": "Run unit tests and static analysis in the sandbox",
    "browser": "Headless browser automation (Playwright) in the sandbox",
    "git": "Version generated source code",
    "deploy": "Publish builds to hosting providers",
}

DEFAULT_PERMISSIONS: dict[str, list[str]] = {
    "spec": ["llm", "artifacts"],
    "architect": ["llm", "artifacts"],
    "designer": ["llm", "artifacts"],
    "art_director": ["llm", "artifacts"],
    "asset_gen": ["image_gen", "image_processing", "artifacts"],
    "gameplay": ["llm", "artifacts", "filesystem", "code_executor", "test_runner"],
    "assembly": ["artifacts", "filesystem", "code_executor", "test_runner", "git"],
    "qa": ["llm", "artifacts", "filesystem", "test_runner", "browser", "code_executor"],
    "release": ["artifacts", "deploy"],
}

_SECRET_HINTS = ("key", "token", "secret", "password", "authorization")


class ToolPermissionError(PermissionError):
    pass


def _summarize(v: Any, depth: int = 0) -> Any:
    if isinstance(v, str):
        return v if len(v) <= 400 else v[:400] + f"... (+{len(v) - 400} chars)"
    if isinstance(v, bytes):
        return f"<{len(v)} bytes>"
    if isinstance(v, dict):
        return {k: ("<redacted>" if any(h in k.lower() for h in _SECRET_HINTS) else _summarize(x, depth + 1))
                for k, x in list(v.items())[:30]}
    if isinstance(v, (list, tuple)):
        return [_summarize(x, depth + 1) for x in v[:20]] + ([f"... (+{len(v) - 20})"] if len(v) > 20 else [])
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    if hasattr(v, "__name__"):
        return f"<{v.__name__}>"
    return f"<{type(v).__name__}>"


class ToolCallRecorder:
    """Context manager recording one tool invocation (persisted immediately, visible live in the UI)."""

    def __init__(self, ctx: AgentContext, tool: str, args: dict[str, Any]) -> None:
        self.ctx, self.tool, self.args = ctx, tool, args
        self.result: dict[str, Any] = {}
        self.id = new_id("tc")

    def __enter__(self) -> ToolCallRecorder:
        family = self.tool.split(".")[0]
        if family not in self.ctx.allowed_tools:
            raise ToolPermissionError(f"agent '{self.ctx.agent_id}' is not permitted to use tool '{family}'")
        self.ctx.check_cancelled()
        self.t0 = time.monotonic()
        with session_scope() as s:
            s.add(ToolCall(id=self.id, task_id=self.ctx.task_id, project_id=self.ctx.project_id, tool=self.tool,
                           args=_summarize(self.args), status="running", attempt=self.ctx.attempt,
                           started_at=utcnow()))
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        ms = int((time.monotonic() - self.t0) * 1000)
        status = "error" if exc else "ok"
        result = {"error": str(exc)[:2000]} if exc else _summarize(self.result)
        if exc and "cost_usd" in self.result:  # failed calls are still billed: keep their (estimated) cost
            result["cost_usd"] = self.result["cost_usd"]
        with session_scope() as s:
            tc = s.get(ToolCall, self.id)
            if tc:
                tc.status, tc.result, tc.duration_ms = status, result, ms
            bus.emit(s, bus.TOOL_CALLED, self.ctx.project_id, {"tool": self.tool, "status": status, "duration_ms": ms},
                     task_id=self.ctx.task_id, agent=self.ctx.agent_id)
