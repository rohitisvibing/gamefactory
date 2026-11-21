from __future__ import annotations

from typing import Any

from gameforge.db.models import Project, Release, Task, TaskLog, ToolCall
from gameforge.orchestrator.pipeline import AGENT_NAMES


def iso(dt) -> str | None:  # noqa: ANN001
    return dt.isoformat() if dt else None


def project_out(p: Project, counts: dict[str, int] | None = None) -> dict[str, Any]:
    duration = None
    if p.started_at:
        end = p.completed_at
        duration = (end - p.started_at).total_seconds() if end else None
    return {
        "id": p.id, "title": p.title, "request": p.request, "genre": p.genre, "theme": p.theme,
        "difficulty": p.difficulty, "platform": p.platform, "options": p.options, "status": p.status,
        "template": p.template, "fix_iteration": p.fix_iteration, "approved": p.approved, "summary": p.summary,
        "error": p.error, "memory": p.memory, "created_at": iso(p.created_at), "updated_at": iso(p.updated_at),
        "started_at": iso(p.started_at), "completed_at": iso(p.completed_at), "duration_s": duration,
        "task_counts": counts or {},
    }


def task_out(t: Task) -> dict[str, Any]:
    duration = None
    if t.started_at:
        end = t.finished_at
        duration = (end - t.started_at).total_seconds() if end else None
    return {
        "id": t.id, "project_id": t.project_id, "agent": t.agent, "agent_name": AGENT_NAMES.get(t.agent, t.agent),
        "name": t.name, "stage": t.stage, "kind": t.kind, "status": t.status, "priority": t.priority,
        "attempt": t.attempt, "max_attempts": t.max_attempts, "iteration": t.iteration, "fix_of": t.fix_of,
        "input": t.input, "output": t.output, "error": t.error, "error_history": t.error_history,
        "worker_id": t.worker_id, "tokens_in": t.tokens_in, "tokens_out": t.tokens_out,
        "cost_usd": round(t.cost_usd or 0, 5), "created_at": iso(t.created_at), "started_at": iso(t.started_at),
        "finished_at": iso(t.finished_at), "duration_s": duration, "lease_until": iso(t.lease_until),
        "run_after": iso(t.run_after), "timeout_seconds": t.timeout_seconds,
    }


def tool_call_out(c: ToolCall) -> dict[str, Any]:
    return {"id": c.id, "tool": c.tool, "args": c.args, "result": c.result, "status": c.status,
            "duration_ms": c.duration_ms, "attempt": c.attempt, "started_at": iso(c.started_at)}


def log_out(l: TaskLog) -> dict[str, Any]:
    return {"id": l.id, "level": l.level, "message": l.message, "attempt": l.attempt, "ts": iso(l.ts)}


def release_out(r: Release) -> dict[str, Any]:
    return {"id": r.id, "build_version": r.build_version, "provider": r.provider, "status": r.status,
            "is_public": r.is_public, "url": r.url, "details": r.details, "created_at": iso(r.created_at)}
