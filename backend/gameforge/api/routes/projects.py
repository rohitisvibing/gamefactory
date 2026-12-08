from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gameforge.api.serializers import log_out, project_out, release_out, task_out, tool_call_out
from gameforge.db.models import Artifact, Event, Project, Release, Task, TaskDependency, TaskLog, ToolCall
from gameforge.db.session import get_db
from gameforge.events.bus import serialize
from gameforge.harness import artifacts as store
from gameforge.harness.artifacts import serialize_artifact
from gameforge.orchestrator import service

router = APIRouter(prefix="/api/projects", tags=["projects"])


class Budgets(BaseModel):
    max_cost_usd_per_project: float | None = Field(default=None, ge=0)
    max_cost_usd_per_task: float | None = Field(default=None, ge=0)


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=3, max_length=8000)
    genre: str = Field(default="auto", max_length=40, description="Optional genre hint ('auto' = infer from request)")
    theme: str = Field(default="", max_length=200)
    difficulty: Literal["easy", "normal", "hard"] = "normal"
    platform: Literal["web_desktop", "web_mobile", "web_responsive"] = "web_responsive"
    level_count: int | None = Field(default=None, ge=1, le=30)
    require_approval: bool = False
    max_fix_iterations: int | None = Field(default=None, ge=0, le=6)
    inject_defect: Literal["none", "code_type_error", "runtime_error"] = "none"
    budgets: Budgets | None = None


def _counts(db: Session, project_ids: list[str]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {pid: {} for pid in project_ids}
    if not project_ids:
        return out
    for pid, status, n in db.execute(select(Task.project_id, Task.status, func.count()).where(
            Task.project_id.in_(project_ids)).group_by(Task.project_id, Task.status)):
        out[pid][status] = n
    return out


def latest_agent_status(rows: list[tuple[str, str, str]]) -> dict[str, dict[str, str]]:
    """(project, agent, status) rows, oldest first -> each agent's current status. Superseded tasks don't count."""
    out: dict[str, dict[str, str]] = {}
    for pid, agent, status in rows:
        if status != "superseded":
            out.setdefault(pid, {})[agent] = status
    return out


def pick_cover(names: list[tuple[str, str]]) -> str | None:
    """(artifact id, name) screenshots, newest first -> the best picture of the game itself from the newest build."""
    if not names:
        return None
    build = names[0][1].split("/screenshots/")[0]
    newest = [(i, n.rsplit("/", 1)[-1]) for i, n in names if n.split("/screenshots/")[0] == build]
    for want in ("gameplay-b", "gameplay", "midplay", "play", "level"):
        for i, n in sorted(newest, key=lambda x: x[1]):
            if want in n and "complete" not in n:
                return i
    return newest[0][0]


def _covers(db: Session, ids: list[str]) -> dict[str, str | None]:
    by: dict[str, list[tuple[str, str]]] = {}
    for pid, aid, name in db.execute(select(Artifact.project_id, Artifact.id, Artifact.name).where(
            Artifact.project_id.in_(ids), Artifact.type == "screenshot").order_by(Artifact.created_at.desc())):
        by.setdefault(pid, []).append((aid, name))
    return {pid: pick_cover(v) for pid, v in by.items()}


def _agents(db: Session, ids: list[str]) -> dict[str, dict[str, str]]:
    return latest_agent_status([tuple(r) for r in db.execute(  # type: ignore[misc]
        select(Task.project_id, Task.agent, Task.status).where(Task.project_id.in_(ids)).order_by(Task.created_at))])


@router.post("", status_code=201)
def create_project(body: ProjectCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    options: dict[str, Any] = {"require_approval": body.require_approval}
    if body.level_count:
        options["level_count"] = body.level_count
    if body.max_fix_iterations is not None:
        options["max_fix_iterations"] = body.max_fix_iterations
    if body.inject_defect != "none":
        options["inject_defect"] = body.inject_defect
    if body.budgets:
        options["budgets"] = {k: v for k, v in body.budgets.model_dump().items() if v is not None}
    p = service.create_project(db, title=body.title, request=body.description, genre=body.genre, theme=body.theme,
                               difficulty=body.difficulty, platform=body.platform, options=options)
    db.flush()
    return project_out(p, _counts(db, [p.id])[p.id])


@router.get("")
def list_projects(status: str | None = None, limit: int = Query(100, le=500), db: Session = Depends(get_db)):
    q = select(Project).order_by(Project.created_at.desc()).limit(limit)
    if status:
        q = q.where(Project.status == status)
    rows = db.scalars(q).all()
    counts = _counts(db, [p.id for p in rows])
    ids = [p.id for p in rows]
    agents, covers = _agents(db, ids), _covers(db, ids)
    return [{**project_out(p, counts[p.id]), "agents": agents.get(p.id, {}), "cover": covers.get(p.id)} for p in rows]


def _get(db: Session, pid: str) -> Project:
    p = db.get(Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    return p


@router.get("/{pid}")
def get_project(pid: str, db: Session = Depends(get_db)):
    p = _get(db, pid)
    out = project_out(p, _counts(db, [pid])[pid])
    out["agents"], out["cover"] = _agents(db, [pid]).get(pid, {}), _covers(db, [pid]).get(pid)
    out["releases"] = [release_out(r) for r in db.scalars(select(Release).where(Release.project_id == pid)
                                                          .order_by(Release.created_at.desc()))]
    out["cost_usd"] = round(db.scalar(select(func.coalesce(func.sum(Task.cost_usd), 0.0))
                                      .where(Task.project_id == pid)) or 0.0, 5)
    out["tokens"] = int(db.scalar(select(func.coalesce(func.sum(Task.tokens_in + Task.tokens_out), 0))
                                  .where(Task.project_id == pid)) or 0)
    return out


@router.get("/{pid}/graph")
def get_graph(pid: str, db: Session = Depends(get_db)):
    """Tasks (nodes) + dependencies (edges) + artifacts per task, for the control-room DAG."""
    _get(db, pid)
    tasks = db.scalars(select(Task).where(Task.project_id == pid).order_by(Task.created_at)).all()
    ids = [t.id for t in tasks]
    deps = db.execute(select(TaskDependency).where(TaskDependency.task_id.in_(ids))).scalars().all() if ids else []
    arts = db.scalars(select(Artifact).where(Artifact.project_id == pid).order_by(Artifact.created_at)).all()
    by_task: dict[str, list[dict]] = {}
    for a in arts:
        if a.task_id:
            by_task.setdefault(a.task_id, []).append({"id": a.id, "name": a.name, "type": a.type, "version": a.version,
                                                      "provenance": a.provenance})
    last_logs = {}
    for tid, msg in db.execute(
        select(TaskLog.task_id, TaskLog.message).distinct(TaskLog.task_id)
        .where(TaskLog.project_id == pid).order_by(TaskLog.task_id, TaskLog.id.desc())
    ):
        last_logs[tid] = msg
    tool_counts = dict(db.execute(select(ToolCall.task_id, func.count()).where(ToolCall.project_id == pid)
                                  .group_by(ToolCall.task_id)).all())
    nodes = []
    for t in tasks:
        n = task_out(t)
        n.pop("input", None)
        n["output_summary"] = (t.output or {}).get("summary")
        n["verdict"] = (t.output or {}).get("verdict")
        n["strategy"] = (t.output or {}).get("strategy")
        n["artifacts"] = by_task.get(t.id, [])
        n["latest_log"] = last_logs.get(t.id)
        n["tool_calls"] = tool_counts.get(t.id, 0)
        nodes.append(n)
    # artifact handoff labels on edges: what the upstream task produced that downstream consumes
    consumed: dict[str, set[str]] = {}
    for t in tasks:
        for name, ref in ((t.output or {}).get("resolved_inputs") or (t.input or {}).get("resolved_inputs") or {}).items():
            consumed.setdefault(t.id, set()).add(ref["id"])
    art_owner = {a.id: (a.task_id, a.name) for a in arts}
    edges = []
    for d in deps:
        handoff = [art_owner[aid][1] for aid in consumed.get(d.task_id, set())
                   if aid in art_owner and art_owner[aid][0] == d.depends_on_id]
        edges.append({"id": f"{d.depends_on_id}->{d.task_id}", "source": d.depends_on_id, "target": d.task_id,
                      "artifacts": sorted(handoff)})
    # data-flow edges for consumed artifacts whose producer is not a direct dependency
    direct = {(e["source"], e["target"]) for e in edges}
    for tid, aids in consumed.items():
        producers: dict[str, list[str]] = {}
        for aid in aids:
            if aid in art_owner and art_owner[aid][0] and (art_owner[aid][0], tid) not in direct:
                producers.setdefault(art_owner[aid][0], []).append(art_owner[aid][1])
        for src, names in producers.items():
            edges.append({"id": f"{src}=>{tid}", "source": src, "target": tid, "artifacts": sorted(names),
                          "data_only": True})
    last_seq = db.scalar(select(func.max(Event.seq)).where(Event.project_id == pid)) or 0
    return {"nodes": nodes, "edges": edges, "last_event_seq": last_seq}


@router.get("/{pid}/tasks/{tid}")
def get_task(pid: str, tid: str, db: Session = Depends(get_db)):
    t = db.get(Task, tid)
    if not t or t.project_id != pid:
        raise HTTPException(404, "task not found")
    out = task_out(t)
    out["tool_calls"] = [tool_call_out(c) for c in db.scalars(select(ToolCall).where(ToolCall.task_id == tid)
                                                               .order_by(ToolCall.started_at))]
    out["logs"] = [log_out(l) for l in db.scalars(select(TaskLog).where(TaskLog.task_id == tid).order_by(TaskLog.id))]
    out["artifacts"] = [serialize_artifact(a) for a in db.scalars(select(Artifact).where(Artifact.task_id == tid)
                                                                  .order_by(Artifact.created_at))]
    refs = (t.output or {}).get("resolved_inputs") or (t.input or {}).get("resolved_inputs") or {}
    inputs = []
    for name, ref in refs.items():
        a = db.get(Artifact, ref["id"])
        if a:
            inputs.append(serialize_artifact(a))
    out["input_artifacts"] = inputs
    out["dependencies"] = [d for (d,) in db.execute(select(TaskDependency.depends_on_id)
                                                     .where(TaskDependency.task_id == tid))]
    return out


@router.get("/{pid}/artifacts")
def list_artifacts(pid: str, all_versions: bool = False, prefix: str | None = None, db: Session = Depends(get_db)):
    _get(db, pid)
    q = select(Artifact).where(Artifact.project_id == pid).order_by(Artifact.name, Artifact.version.desc())
    if prefix:
        q = q.where(Artifact.name.startswith(prefix))
    rows = db.scalars(q).all()
    if all_versions:
        return [serialize_artifact(a) for a in rows]
    latest: dict[str, dict] = {}
    for a in rows:
        if a.name not in latest:
            latest[a.name] = {**serialize_artifact(a), "versions": 1}
        else:
            latest[a.name]["versions"] += 1
    return list(latest.values())


@router.get("/{pid}/events")
def list_events(pid: str, after: int = 0, limit: int = Query(500, le=2000), db: Session = Depends(get_db)):
    rows = db.scalars(select(Event).where(Event.project_id == pid, Event.seq > after).order_by(Event.seq)
                      .limit(limit)).all()
    return [serialize(e) for e in rows]


@router.get("/{pid}/releases")
def list_releases(pid: str, db: Session = Depends(get_db)):
    return [release_out(r) for r in db.scalars(select(Release).where(Release.project_id == pid)
                                               .order_by(Release.created_at.desc()))]


@router.post("/{pid}/cancel")
def cancel(pid: str, db: Session = Depends(get_db)):
    p = _get(db, pid)
    if p.status in ("completed", "failed", "cancelled"):
        raise HTTPException(409, f"project already {p.status}")
    service.cancel_project(db, p)
    return {"status": p.status}


@router.post("/{pid}/approve")
def approve(pid: str, db: Session = Depends(get_db)):
    p = _get(db, pid)
    service.approve_release(db, p)
    return {"status": p.status, "approved": True}


@router.post("/{pid}/tasks/{tid}/retry")
def retry(pid: str, tid: str, db: Session = Depends(get_db)):
    t = db.get(Task, tid)
    if not t or t.project_id != pid:
        raise HTTPException(404, "task not found")
    if t.status != "failed":
        raise HTTPException(409, "only failed tasks can be retried")
    service.retry_task(db, t)
    return task_out(t)


@router.post("/{pid}/references", status_code=201)
async def upload_reference(pid: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    _get(db, pid)
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(415, "reference must be an image")
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, "max 8 MB")
    safe = "".join(ch for ch in (file.filename or "reference") if ch.isalnum() or ch in "._-")[:80]
    a = store.publish(project_id=pid, task_id=None, agent="user", name=f"references/{safe}", data=data,
                      type="reference", provenance="user", content_type=file.content_type)
    return serialize_artifact(a)
