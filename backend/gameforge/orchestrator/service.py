"""Orchestrator: owns task creation, dependency resolution, retries, fix loops and project lifecycle.

Agents never talk to each other; they publish artifacts and report results, and the orchestrator
decides what runs next.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from gameforge.config import get_settings
from gameforge.db.models import Project, Task, TaskDependency
from gameforge.events import bus
from gameforge.ids import new_id, utcnow
from gameforge.orchestrator.pipeline import (
    AGENT_NAMES,
    AGENT_STAGES,
    INTAKE,
    STAGE_PRIORITY,
    TIMEOUTS,
    PlannedTask,
    validate_plan,
)

FIXABLE_AGENTS = {"mechanics", "asset_gen", "levels", "designer", "art_director", "level_designer"}
ACTIVE = ("pending", "ready", "running", "awaiting_approval")


def _set_project_status(session: Session, project: Project, status: str, error: str | None = None) -> None:
    if project.status == status:
        return
    project.status = status
    if error:
        project.error = error
    if status in ("completed", "failed", "cancelled"):
        project.completed_at = utcnow()
    bus.emit(session, bus.PROJECT_STATUS, project.id, {"status": status, "error": error})


def add_task(session: Session, project: Project, planned: PlannedTask, *, depends_on: list[str],
             iteration: int = 0, kind: str = "normal", fix_of: str | None = None,
             extra_input: dict[str, Any] | None = None) -> Task:
    stage = AGENT_STAGES[planned.agent]
    policy = get_retry_policy(session)
    t = Task(
        id=new_id("task"),
        project_id=project.id,
        agent=planned.agent,
        name=planned.name,
        stage=stage,
        kind=kind,
        status="pending",
        priority=STAGE_PRIORITY[stage],
        max_attempts=policy.get(planned.agent, policy.get("default", 3)),
        timeout_seconds=TIMEOUTS.get(planned.agent, 900),
        iteration=iteration,
        fix_of=fix_of,
        idempotency_key=f"{project.id}:{planned.key}:{iteration}:{kind}",
        input={"key": planned.key, **(extra_input or {})},
        created_at=utcnow(),
    )
    session.add(t)
    session.flush()
    for d in depends_on:
        session.add(TaskDependency(task_id=t.id, depends_on_id=d))
    session.flush()
    bus.emit(session, bus.TASK_CREATED, project.id,
             {"name": t.name, "stage": stage, "kind": kind, "iteration": iteration, "depends_on": depends_on,
              "agent_name": AGENT_NAMES[planned.agent]},
             task_id=t.id, agent=t.agent)
    return t


def get_retry_policy(session: Session) -> dict[str, int]:
    from gameforge.db.models import Setting

    s = session.get(Setting, "retry_policy")
    return {"default": 3, **((s.value or {}).get("max_attempts", {}) if s else {})}


def create_project(session: Session, *, title: str, request: str, genre: str = "auto", theme: str = "",
                   difficulty: str = "normal", platform: str = "web_responsive",
                   options: dict[str, Any] | None = None) -> Project:
    p = Project(id=new_id("proj"), title=title, request=request, genre=genre, theme=theme,
                difficulty=difficulty, platform=platform, options=options or {}, status="queued",
                memory={"notes": []}, summary={}, created_at=utcnow())
    session.add(p)
    session.flush()
    bus.emit(session, bus.PROJECT_CREATED, p.id, {"title": title, "genre": genre})
    keys: dict[str, str] = {}
    for planned in INTAKE:
        t = add_task(session, p, planned, depends_on=[keys[d] for d in planned.depends_on])
        keys[planned.key] = t.id
    promote(session, p)
    return p


def expand_plan(session: Session, project: Project, architect_task: Task, plan_tasks: list[dict]) -> None:
    """Materialise the architect's production plan as tasks in the DAG."""
    errors = validate_plan(plan_tasks)
    if errors:
        raise ValueError("invalid production plan: " + "; ".join(errors))
    keys: dict[str, str] = {}
    remaining = list(plan_tasks)
    while remaining:  # topological insertion
        progressed = False
        for pt in list(remaining):
            if all(d in keys for d in pt["depends_on"]):
                deps = [keys[d] for d in pt["depends_on"]] or [architect_task.id]
                t = add_task(session, project, PlannedTask(pt["key"], pt["agent"], pt["name"], tuple(pt["depends_on"])),
                             depends_on=deps)
                keys[pt["key"]] = t.id
                remaining.remove(pt)
                progressed = True
        if not progressed:
            raise ValueError("plan could not be ordered")
    bus.emit(session, bus.PLAN_EXPANDED, project.id, {"tasks": len(plan_tasks)}, task_id=architect_task.id,
             agent="architect")


def promote(session: Session, project: Project) -> list[Task]:
    """Move pending tasks whose dependencies all succeeded to ready (or awaiting_approval)."""
    if project.status not in ("queued", "running", "awaiting_approval"):
        return []
    rows = session.execute(
        text(
            """
            SELECT t.id FROM tasks t
            WHERE t.project_id = :pid AND t.status = 'pending'
              AND NOT EXISTS (
                SELECT 1 FROM task_dependencies d JOIN tasks p ON p.id = d.depends_on_id
                WHERE d.task_id = t.id AND p.status <> 'succeeded')
            FOR UPDATE OF t
            """
        ),
        {"pid": project.id},
    ).all()
    promoted = []
    for (tid,) in rows:
        t = session.get(Task, tid)
        assert t
        needs_approval = t.agent == "release" and project.options.get("require_approval") and not project.approved
        if needs_approval:
            t.status = "awaiting_approval"
            _set_project_status(session, project, "awaiting_approval")
            bus.emit(session, bus.TASK_AWAITING_APPROVAL, project.id, {"name": t.name}, task_id=t.id, agent=t.agent)
        else:
            t.status = "ready"
            bus.emit(session, bus.TASK_READY, project.id, {"name": t.name}, task_id=t.id, agent=t.agent)
        promoted.append(t)
    return promoted


def mark_started(session: Session, task: Task) -> None:
    project = session.get(Project, task.project_id)
    assert project
    if project.status == "queued":
        project.started_at = project.started_at or utcnow()
        _set_project_status(session, project, "running")
    bus.emit(session, bus.TASK_STARTED, task.project_id,
             {"name": task.name, "attempt": task.attempt, "worker": task.worker_id, "iteration": task.iteration},
             task_id=task.id, agent=task.agent)


def on_success(session: Session, task: Task, output: dict[str, Any]) -> None:
    project = session.get(Project, task.project_id, with_for_update=True)
    assert project
    task.status = "succeeded"
    task.output = output
    task.finished_at = utcnow()
    task.lease_until = None
    duration = (task.finished_at - task.started_at).total_seconds() if task.started_at else None
    bus.emit(session, bus.TASK_COMPLETED, project.id,
             {"name": task.name, "message": output.get("summary", ""), "artifact_ids": output.get("artifact_ids", []),
              "duration_s": duration, "verdict": output.get("verdict")},
             task_id=task.id, agent=task.agent)

    if project.status == "cancelled":
        return
    if task.agent == "architect" and output.get("plan_tasks"):
        project.template = output.get("template")
        expand_plan(session, project, task, output["plan_tasks"])
    if output.get("needs_fix"):
        trigger_fix_loop(session, project, task, output.get("bugs", []), output.get("bug_report_artifact_id"))
    if task.agent == "release":
        project.summary = {**project.summary, **output.get("project_summary", {})}
        _set_project_status(session, project, "completed")
        return
    if project.status == "awaiting_approval" and not session.execute(
        select(Task.id).where(Task.project_id == project.id, Task.status == "awaiting_approval")
    ).first():
        _set_project_status(session, project, "running")
    promote(session, project)


def on_failure(session: Session, task: Task, error: str, *, retryable: bool = True) -> None:
    project = session.get(Project, task.project_id, with_for_update=True)
    assert project
    task.error = error
    task.error_history = [*task.error_history, {"attempt": task.attempt, "error": error[:4000], "at": utcnow().isoformat()}]
    task.lease_until = None
    task.worker_id = None
    if project.status == "cancelled" or task.cancel_requested:
        task.status = "cancelled"
        task.finished_at = utcnow()
        bus.emit(session, bus.TASK_CANCELLED, project.id, {"name": task.name}, task_id=task.id, agent=task.agent)
        return
    if retryable and task.attempt < task.max_attempts:
        delay = min(120, 5 * (2 ** (task.attempt - 1)))
        task.status = "ready"
        task.run_after = utcnow() + timedelta(seconds=delay)
        bus.emit(session, bus.TASK_RETRYING, project.id,
                 {"name": task.name, "error": error[:1000], "attempt": task.attempt, "retry_in_s": delay},
                 task_id=task.id, agent=task.agent)
        return
    task.status = "failed"
    task.finished_at = utcnow()
    bus.emit(session, bus.TASK_FAILED, project.id, {"name": task.name, "error": error[:2000], "attempt": task.attempt},
             task_id=task.id, agent=task.agent)
    _cancel_pending(session, project)
    _set_project_status(session, project, "failed", f"{AGENT_NAMES.get(task.agent, task.agent)} failed: {error[:500]}")


def _cancel_pending(session: Session, project: Project) -> None:
    for t in session.scalars(select(Task).where(Task.project_id == project.id, Task.status.in_(ACTIVE))):
        if t.status == "running":
            t.cancel_requested = True
        else:
            t.status = "cancelled"
            t.finished_at = utcnow()
            bus.emit(session, bus.TASK_CANCELLED, project.id, {"name": t.name}, task_id=t.id, agent=t.agent)


def trigger_fix_loop(session: Session, project: Project, source: Task, bugs: list[dict],
                     bug_report_artifact_id: str | None) -> None:
    """Route bugs to owning agents, then rebuild and re-test. Release is re-pointed at the new QA task."""
    max_iter = int(project.options.get("max_fix_iterations") or get_settings().max_fix_iterations)
    release = session.scalars(
        select(Task).where(Task.project_id == project.id, Task.agent == "release", Task.status.in_(ACTIVE))
    ).first()
    if project.fix_iteration >= max_iter:
        bus.emit(session, bus.FIX_LOOP, project.id,
                 {"exhausted": True, "iteration": project.fix_iteration, "bugs": len(bugs)},
                 task_id=source.id, agent="orchestrator")
        _cancel_pending(session, project)
        _set_project_status(session, project, "failed",
                            f"QA still failing after {project.fix_iteration} correction iteration(s); see bug-report.json")
        return
    project.fix_iteration += 1
    it = project.fix_iteration
    # Tasks waiting on the failed output (e.g. QA after a failed build) are superseded by the new iteration.
    stale = session.scalars(
        select(Task).join(TaskDependency, TaskDependency.task_id == Task.id)
        .where(TaskDependency.depends_on_id == source.id, Task.status == "pending", Task.agent != "release")
    ).all()
    for t in stale:
        t.status = "superseded"
        t.finished_at = utcnow()
        bus.emit(session, bus.TASK_CANCELLED, project.id, {"name": t.name, "superseded": True}, task_id=t.id,
                 agent=t.agent)
    owners = sorted({b.get("owner_agent") for b in bugs if b.get("owner_agent") in FIXABLE_AGENTS})
    fix_ids: list[str] = []
    for owner in owners:
        owner_bugs = [b for b in bugs if b.get("owner_agent") == owner]
        t = add_task(
            session, project,
            PlannedTask(owner, owner, f"Fix: {AGENT_NAMES[owner]} ({len(owner_bugs)} bug{'s' if len(owner_bugs) != 1 else ''})", ()),
            depends_on=[source.id], iteration=it, kind="fix", fix_of=source.id,
            extra_input={"bugs": owner_bugs, "bug_report_artifact_id": bug_report_artifact_id},
        )
        fix_ids.append(t.id)
    asm = add_task(session, project, PlannedTask("assembly", "assembly", f"Re-assemble build (iteration {it})", ()),
                   depends_on=fix_ids or [source.id], iteration=it, kind="fix", fix_of=source.id,
                   extra_input={"bugs": [b for b in bugs if b.get("owner_agent") == "assembly"]})
    qa = add_task(session, project, PlannedTask("qa", "qa", f"Re-test build (iteration {it})", ()),
                  depends_on=[asm.id], iteration=it, kind="fix", fix_of=source.id)
    if release is not None:
        session.execute(delete(TaskDependency).where(TaskDependency.task_id == release.id))
        session.add(TaskDependency(task_id=release.id, depends_on_id=qa.id))
        if release.status != "pending":
            release.status = "pending"
    bus.emit(session, bus.FIX_LOOP, project.id,
             {"iteration": it, "owners": owners, "bugs": len(bugs), "fix_task_ids": fix_ids,
              "assembly_task_id": asm.id, "qa_task_id": qa.id},
             task_id=source.id, agent="orchestrator")


def cancel_project(session: Session, project: Project) -> None:
    _cancel_pending(session, project)
    _set_project_status(session, project, "cancelled")


def approve_release(session: Session, project: Project) -> None:
    project.approved = True
    for t in session.scalars(select(Task).where(Task.project_id == project.id, Task.status == "awaiting_approval")):
        t.status = "ready"
        bus.emit(session, bus.TASK_READY, project.id, {"name": t.name, "approved": True}, task_id=t.id, agent=t.agent)
    if project.status == "awaiting_approval":
        _set_project_status(session, project, "running")


def retry_task(session: Session, task: Task) -> None:
    """Manual retry of a failed task (resumes a failed project)."""
    project = session.get(Project, task.project_id)
    assert project
    task.status = "ready"
    task.attempt = 0
    task.error = None
    task.run_after = None
    for t in session.scalars(select(Task).where(Task.project_id == project.id, Task.status == "cancelled")):
        t.status = "pending"
        t.cancel_requested = False
    project.error = None
    _set_project_status(session, project, "running")
    bus.emit(session, bus.TASK_READY, project.id, {"name": task.name, "manual_retry": True}, task_id=task.id,
             agent=task.agent)
