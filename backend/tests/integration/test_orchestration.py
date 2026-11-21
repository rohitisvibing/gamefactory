"""Integration tests: durable queue semantics, lease recovery, cancellation, and a full pipeline run.

Requires: docker compose up -d postgres s3, the gameforge-sandbox image, and no other workers running.
Run with: GAMEFORGE_INTEGRATION=1 uv run pytest tests/integration
"""

import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import select

from gameforge.db.models import Artifact, Event, Project, Release, Task
from gameforge.db.session import session_scope
from gameforge.ids import utcnow
from gameforge.orchestrator import queue, service

pytestmark = pytest.mark.integration


def make_project(**opts):
    with session_scope() as s:
        p = service.create_project(s, title="Test Pop", request="underwater bubble shooter with power-ups, 5 levels",
                                   difficulty="easy", options=opts)
        return p.id


def test_claim_is_exclusive_under_concurrency():
    pids = [make_project() for _ in range(3)]
    claimed: list[str] = []
    lock = threading.Lock()

    def worker(n):
        with session_scope() as s:
            t = queue.claim(s, f"test-w{n}", 60)
            if t:
                with lock:
                    claimed.append(t.id)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(claimed) == len(set(claimed)) >= 3
    with session_scope() as s:
        for pid in pids:
            service.cancel_project(s, s.get(Project, pid))


def test_expired_lease_is_reclaimed_and_retried():
    pid = make_project()
    with session_scope() as s:
        t = queue.claim(s, "dead-worker", 60)
        assert t is not None
        tid = t.id
        t.lease_until = utcnow() - timedelta(seconds=5)
    with session_scope() as s:
        assert tid in queue.reclaim_expired(s)
    with session_scope() as s:
        t = s.get(Task, tid)
        assert t.status == "ready" and t.worker_id is None and t.attempt == 1
        assert any("lease expired" in h["error"] for h in t.error_history)
        assert s.scalars(select(Event).where(Event.task_id == tid, Event.type == "agent.retrying")).first()
        service.cancel_project(s, s.get(Project, pid))


def test_reclaim_after_cancel_does_not_requeue():
    pid = make_project()
    with session_scope() as s:
        t = queue.claim(s, "dying-worker", 60)
        tid = t.id
        service.cancel_project(s, s.get(Project, pid))
        assert s.get(Task, tid).cancel_requested
        s.get(Task, tid).lease_until = utcnow() - timedelta(seconds=5)
    with session_scope() as s:
        queue.reclaim_expired(s)
    with session_scope() as s:
        assert s.get(Task, tid).status == "cancelled"


def test_cancel_marks_pending_tasks_cancelled():
    pid = make_project()
    with session_scope() as s:
        service.cancel_project(s, s.get(Project, pid))
    with session_scope() as s:
        statuses = {t.status for t in s.scalars(select(Task).where(Task.project_id == pid))}
        assert statuses == {"cancelled"}
        assert s.get(Project, pid).status == "cancelled"


def test_full_pipeline_with_injected_defect_fix_loop():
    """End-to-end: request -> agents -> build -> QA catches injected type error -> fix -> QA pass -> release."""
    from gameforge.worker.__main__ import Worker

    pid = make_project(inject_defect="hooks_type_error", level_count=4)
    w = Worker()
    th = threading.Thread(target=w.main, daemon=True)
    th.start()
    deadline = time.time() + 900
    status = None
    while time.time() < deadline:
        with session_scope() as s:
            status = s.get(Project, pid).status
        if status in ("completed", "failed", "cancelled"):
            break
        time.sleep(3)
    w.stop.set()
    with session_scope() as s:
        p = s.get(Project, pid)
        tasks = s.scalars(select(Task).where(Task.project_id == pid)).all()
        assert status == "completed", (p.error, [(t.agent, t.status, t.error) for t in tasks])
        assert p.fix_iteration == 1
        fix = [t for t in tasks if t.kind == "fix"]
        assert {t.agent for t in fix} >= {"mechanics", "assembly", "qa"}
        qa = [t for t in tasks if t.agent == "qa" and t.status == "succeeded"]
        assert qa[-1].output["verdict"] == "pass"
        names = {a.name for a in s.scalars(select(Artifact).where(Artifact.project_id == pid))}
        for required in ("game-spec.json", "architecture.md", "levels.json", "asset-manifest.json", "hooks.ts",
                         "source.zip", "build.zip", "test-report.json", "bug-report.json", "release-notes.md"):
            assert required in names
        assert any(n.startswith("assets/bubble_") for n in names)
        assert any(n.startswith("qa/") and n.endswith(".png") for n in names)
        rel = s.scalars(select(Release).where(Release.project_id == pid)).all()
        assert rel and rel[0].provider == "local_preview" and rel[0].status == "succeeded" and not rel[0].is_public
