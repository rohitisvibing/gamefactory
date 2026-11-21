"""Durable Postgres-backed task queue: claim with SKIP LOCKED, leases + heartbeats, reclaim on expiry."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from gameforge.db.models import Project, Task
from gameforge.events import bus
from gameforge.ids import utcnow

CLAIM_SQL = text(
    """
    UPDATE tasks SET status = 'running', worker_id = :worker, attempt = attempt + 1,
           lease_until = now() + make_interval(secs => :lease), started_at = now(), error = NULL
    WHERE id = (
        SELECT t.id FROM tasks t JOIN projects p ON p.id = t.project_id
        WHERE t.status = 'ready' AND (t.run_after IS NULL OR t.run_after <= now())
          AND p.status IN ('queued', 'running')
        ORDER BY t.priority ASC, t.created_at ASC
        FOR UPDATE OF t SKIP LOCKED
        LIMIT 1
    )
    RETURNING id
    """
)


def claim(session: Session, worker_id: str, lease_seconds: int) -> Task | None:
    row = session.execute(CLAIM_SQL, {"worker": worker_id, "lease": lease_seconds}).first()
    if not row:
        return None
    task = session.get(Task, row[0])
    assert task is not None
    session.refresh(task)
    return task


def heartbeat(session: Session, task_id: str, worker_id: str, lease_seconds: int) -> bool:
    """Extend the lease. Returns False if the task was cancelled or reassigned (worker should stop)."""
    r = session.execute(
        text(
            "UPDATE tasks SET lease_until = now() + make_interval(secs => :lease) "
            "WHERE id = :id AND worker_id = :w AND status = 'running' RETURNING cancel_requested"
        ),
        {"id": task_id, "w": worker_id, "lease": lease_seconds},
    ).first()
    return bool(r) and not r[0]


def reclaim_expired(session: Session) -> list[str]:
    """Return tasks whose worker died (lease expired) to the queue, or fail them when out of attempts."""
    rows = session.execute(
        text(
            "SELECT id FROM tasks WHERE status = 'running' AND lease_until < now() FOR UPDATE SKIP LOCKED"
        )
    ).all()
    reclaimed = []
    for (tid,) in rows:
        task = session.get(Task, tid)
        if task is None:
            continue
        msg = f"lease expired (worker {task.worker_id} presumed dead)"
        task.error_history = [*task.error_history, {"attempt": task.attempt, "error": msg, "at": utcnow().isoformat()}]
        task.worker_id = None
        task.lease_until = None
        project = session.get(Project, task.project_id)
        if task.cancel_requested or (project and project.status in ("cancelled", "failed", "completed")):
            task.status = "cancelled"
            task.finished_at = utcnow()
            bus.emit(session, bus.TASK_CANCELLED, task.project_id, {"reason": msg, "reclaimed": True},
                     task_id=task.id, agent=task.agent)
        elif task.attempt >= task.max_attempts:
            task.status = "failed"
            task.error = msg
            task.finished_at = utcnow()
            bus.emit(session, bus.TASK_FAILED, task.project_id, {"error": msg, "reclaimed": True},
                     task_id=task.id, agent=task.agent)
        else:
            task.status = "ready"
            task.run_after = utcnow() + timedelta(seconds=2)
            bus.emit(session, bus.TASK_RETRYING, task.project_id, {"reason": msg, "attempt": task.attempt},
                     task_id=task.id, agent=task.agent)
        reclaimed.append(tid)
    return reclaimed
