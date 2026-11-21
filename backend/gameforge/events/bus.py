"""Event bus: every event is persisted to `events` and fanned out via Postgres NOTIFY.

Event schema (see docs/events.md):
    {"seq": 42, "event_type": "agent.completed", "project_id": "...", "agent_id": "...",
     "task_id": "...", "timestamp": "...", "payload": {...}}
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from gameforge.db.models import Event
from gameforge.ids import utcnow

CHANNEL = "gameforge_events"

# Canonical event types
PROJECT_CREATED = "project.created"
PROJECT_STATUS = "project.status_changed"
TASK_CREATED = "task.created"
TASK_READY = "task.ready"
TASK_STARTED = "agent.started"
TASK_PROGRESS = "agent.progress"
TASK_LOG = "agent.log"
TASK_COMPLETED = "agent.completed"
TASK_FAILED = "agent.failed"
TASK_RETRYING = "agent.retrying"
TASK_CANCELLED = "task.cancelled"
TASK_AWAITING_APPROVAL = "task.awaiting_approval"
TOOL_CALLED = "tool.called"
ARTIFACT_CREATED = "artifact.created"
BUILD_PROGRESS = "build.progress"
QA_RESULT = "qa.result"
FIX_LOOP = "orchestrator.fix_loop"
PLAN_EXPANDED = "orchestrator.plan_expanded"
DEPLOY_RESULT = "release.deployed"
ERROR = "error"


def serialize(ev: Event) -> dict[str, Any]:
    return {
        "seq": ev.seq,
        "event_type": ev.type,
        "project_id": ev.project_id,
        "agent_id": ev.agent,
        "task_id": ev.task_id,
        "timestamp": ev.ts.isoformat() if ev.ts else None,
        "payload": ev.payload or {},
    }


def emit(
    session: Session,
    event_type: str,
    project_id: str | None,
    payload: dict[str, Any] | None = None,
    *,
    task_id: str | None = None,
    agent: str | None = None,
) -> Event:
    """Persist an event and NOTIFY listeners. Delivery happens when the transaction commits."""
    ev = Event(type=event_type, project_id=project_id, task_id=task_id, agent=agent, payload=payload or {}, ts=utcnow())
    session.add(ev)
    session.flush()
    note = json.dumps({"seq": ev.seq, "project_id": project_id})
    session.execute(text("SELECT pg_notify(:ch, :p)"), {"ch": CHANNEL, "p": note})
    return ev
