"""Background worker process: claims tasks from the durable queue and runs them through the harness.

Run several of these (`docker compose up --scale worker=3` or multiple `python -m gameforge.worker`).
A killed worker's tasks are reclaimed once their lease expires.
"""

from __future__ import annotations

import logging
import os
import secrets
import signal
import socket
import threading
import time

from sqlalchemy import text

from gameforge.config import get_settings
from gameforge.db.models import Setting, WorkerHeartbeat
from gameforge.db.session import session_scope
from gameforge.harness import runner
from gameforge.ids import utcnow
from gameforge.orchestrator import queue

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("gameforge.worker")


def suspended_for(last: float, now: float, interval: float) -> float:
    """Seconds of unexplained wall-clock gap since the previous heartbeat (0 if none)."""
    gap = now - last - interval
    return gap if gap > max(15.0, interval) else 0.0


class Worker:
    def __init__(self) -> None:
        self.s = get_settings()
        self.id = f"worker-{socket.gethostname()}-{os.getpid()}-{secrets.token_hex(3)}"
        self.stop = threading.Event()
        self.active: dict[str, runner.AgentContext | None] = {}
        self.lock = threading.Lock()

    def concurrency(self) -> int:
        try:
            with session_scope() as s:
                row = s.get(Setting, "worker")
                if row and row.value.get("concurrency"):
                    return max(1, min(32, int(row.value["concurrency"])))
        except Exception:  # noqa: BLE001
            pass
        return self.s.worker_concurrency

    # ------------------------------------------------------------------ loops
    def heartbeat_loop(self) -> None:
        interval = max(5, self.s.lease_seconds // 3)
        last = time.time()
        while not self.stop.wait(interval):
            now = time.time()
            suspended = suspended_for(last, now, interval)
            last = now
            if suspended:
                # The host (or Docker VM) was asleep: every worker's leases look expired. Renew ours first and give
                # peers one round to renew theirs before reclaiming anything.
                log.warning("wall clock jumped %.0fs (host suspended?); renewing leases, skipping reclaim this round",
                            suspended)
            try:
                with session_scope() as s:
                    with self.lock:
                        items = list(self.active.items())
                    for tid, ctx in items:
                        alive = queue.heartbeat(s, tid, self.id, self.s.lease_seconds)
                        if not alive and ctx is not None:
                            ctx.cancel_event.set()
                    hb = s.get(WorkerHeartbeat, self.id)
                    if hb:
                        hb.last_seen = utcnow()
                        hb.active_tasks = len(items)
                    if not suspended:
                        queue.reclaim_expired(s)
            except Exception:  # noqa: BLE001
                log.exception("heartbeat failed")

    def run_one(self, task_id: str) -> None:
        try:
            ctx = runner.build_context(task_id)
            with self.lock:
                self.active[task_id] = ctx
            runner.run_task(ctx)
        except Exception:  # noqa: BLE001
            log.exception("task %s crashed in harness", task_id)
            try:
                from gameforge.db.models import Task
                from gameforge.orchestrator import service

                with session_scope() as s:
                    t = s.get(Task, task_id, with_for_update=True)
                    if t and t.status == "running":
                        service.on_failure(s, t, "harness crash (see worker logs)")
            except Exception:  # noqa: BLE001
                log.exception("could not record failure")
        finally:
            with self.lock:
                self.active.pop(task_id, None)

    def main(self) -> None:
        from gameforge.sandbox.executor import Sandbox

        ok, msg = Sandbox().available()
        pruned = Sandbox().prune_orphans()
        if pruned:
            log.info("removed %d orphaned sandbox container(s)", pruned)
        with session_scope() as s:
            from sqlalchemy.dialects.postgresql import insert

            value = {"available": ok, "message": msg, "worker": self.id, "checked_at": utcnow().isoformat()}
            s.execute(insert(Setting).values(key="sandbox_status", value=value, updated_at=utcnow())
                      .on_conflict_do_update(index_elements=["key"], set_={"value": value, "updated_at": utcnow()}))
            s.merge(WorkerHeartbeat(id=self.id, hostname=socket.gethostname(), concurrency=self.concurrency(),
                                    active_tasks=0, started_at=utcnow(), last_seen=utcnow()))
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        log.info("worker %s started (concurrency=%s, sandbox=%s)", self.id, self.concurrency(), self.s.sandbox_mode)
        idle = 0.5
        while not self.stop.is_set():
            with self.lock:
                busy = len(self.active)
            if busy >= self.concurrency():
                time.sleep(0.3)
                continue
            try:
                with session_scope() as s:
                    task = queue.claim(s, self.id, self.s.lease_seconds)
                    tid = task.id if task else None
            except Exception:  # noqa: BLE001
                log.exception("claim failed")
                time.sleep(2)
                continue
            if tid is None:
                time.sleep(idle)
                idle = min(2.0, idle * 1.3)
                continue
            idle = 0.3
            log.info("claimed %s", tid)
            with self.lock:
                self.active[tid] = None
            threading.Thread(target=self.run_one, args=(tid,), daemon=True, name=f"task-{tid}").start()
        log.info("worker stopping; waiting for %d active tasks", len(self.active))
        deadline = time.time() + 30
        while self.active and time.time() < deadline:
            time.sleep(0.5)
        with session_scope() as s:
            s.execute(text("DELETE FROM workers WHERE id = :id"), {"id": self.id})


def main() -> None:
    w = Worker()

    def _sig(*_: object) -> None:
        w.stop.set()

    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    w.main()


if __name__ == "__main__":
    main()
