"""Artifacts, events (SSE), game preview hosting, system status, dashboard, settings."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from gameforge.agents.registry import all_agents
from gameforge.config import get_settings
from gameforge.db.models import Artifact, Event, Project, Release, Setting, Task, WorkerHeartbeat
from gameforge.db.session import get_db
from gameforge.events.bus import CHANNEL, serialize
from gameforge.harness.artifacts import serialize_artifact
from gameforge.harness.tools import DEFAULT_PERMISSIONS, TOOL_REGISTRY
from gameforge.ids import utcnow
from gameforge.orchestrator.pipeline import AGENT_NAMES
from gameforge.sandbox.executor import Sandbox
from gameforge.storage.s3 import get_store
from gameforge.tools.deploy.adapters import ADAPTERS
from gameforge.tools.images.factory import resolve_image_model, resolve_image_provider_name
from gameforge.tools.llm.factory import resolve_llm_provider_name

router = APIRouter(tags=["system"])


# ------------------------------------------------------------------ artifacts
@router.get("/api/artifacts/{aid}")
def artifact_meta(aid: str, db: Session = Depends(get_db)):
    a = db.get(Artifact, aid)
    if not a:
        raise HTTPException(404, "artifact not found")
    out = serialize_artifact(a)
    out["versions"] = [serialize_artifact(v) for v in db.scalars(
        select(Artifact).where(Artifact.project_id == a.project_id, Artifact.name == a.name)
        .order_by(Artifact.version.desc()))]
    return out


@router.get("/api/artifacts/{aid}/content")
def artifact_content(aid: str, download: bool = False, db: Session = Depends(get_db)):
    a = db.get(Artifact, aid)
    if not a:
        raise HTTPException(404, "artifact not found")
    body, ct, length = get_store().stream(a.storage_key)
    fname = a.name.split("/")[-1]
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Artifact-Version": str(a.version)}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{fname}"'
    return StreamingResponse(body, media_type=a.content_type or ct, headers=headers)


# ------------------------------------------------------------------ playable builds
@router.get("/play/{pid}/latest")
def play_latest(pid: str, db: Session = Depends(get_db)):
    r = db.scalars(select(Release).where(Release.project_id == pid, Release.provider == "local_preview",
                                         Release.status == "succeeded").order_by(Release.created_at.desc())).first()
    if r:
        return RedirectResponse(f"/play/{pid}/{r.build_version}/index.html")
    t = db.scalars(select(Task).where(Task.project_id == pid, Task.agent == "assembly", Task.status == "succeeded")
                   .order_by(Task.finished_at.desc())).first()
    if t and (t.output or {}).get("verdict") == "built":
        return RedirectResponse(f"/play/{pid}/{t.output['build_version']}/index.html")
    raise HTTPException(404, "no build yet")


@router.get("/play/{pid}/{version}/{path:path}")
def play(pid: str, version: int, path: str):
    if ".." in path:
        raise HTTPException(400, "bad path")
    key = f"builds/{pid}/v{version}/{path or 'index.html'}"
    try:
        data = get_store().get(key)
    except Exception:  # noqa: BLE001
        raise HTTPException(404, "file not found") from None
    from gameforge.harness.artifacts import guess_type

    return Response(data, media_type=guess_type(path or "index.html"),
                    headers={"Cache-Control": "public, max-age=300", "Cross-Origin-Resource-Policy": "cross-origin"})


# ------------------------------------------------------------------ events (SSE)
def _dsn() -> str:
    return get_settings().database_url.replace("postgresql+psycopg://", "postgresql://")


@router.get("/api/events/stream")
async def event_stream(request: Request, project_id: str | None = None, after: int | None = None):
    """Server-Sent Events backed by persisted events + Postgres LISTEN/NOTIFY.

    Resumable: pass `after` (or the standard Last-Event-ID header) to replay missed events.
    """
    last_header = request.headers.get("last-event-id")
    start = int(last_header) if last_header and last_header.isdigit() else after

    async def gen():
        conn = await psycopg.AsyncConnection.connect(_dsn(), autocommit=True)
        try:
            await conn.execute(f"LISTEN {CHANNEL}")
            last = start
            if last is None:
                cur = await conn.execute("SELECT coalesce(max(seq), 0) FROM events")
                last = (await cur.fetchone())[0]
            while True:
                if await request.is_disconnected():
                    break
                cur = await conn.execute(
                    "SELECT seq, project_id, type, agent, task_id, payload, ts FROM events "
                    "WHERE seq > %s AND (%s::text IS NULL OR project_id = %s) ORDER BY seq LIMIT 500",
                    (last, project_id, project_id))
                rows = await cur.fetchall()
                for seq, pid, typ, agent, tid, payload, ts in rows:
                    last = seq
                    yield {"id": str(seq), "event": "gameforge", "data": json.dumps({
                        "seq": seq, "event_type": typ, "project_id": pid, "agent_id": agent, "task_id": tid,
                        "timestamp": ts.isoformat(), "payload": payload})}
                if len(rows) == 500:
                    continue
                got = False
                async for _ in conn.notifies(timeout=15, stop_after=1):
                    got = True
                if not got:
                    yield {"event": "ping", "data": "{}"}
        finally:
            await conn.close()

    return EventSourceResponse(gen(), ping=20)


@router.get("/api/events")
def recent_events(limit: int = 50, db: Session = Depends(get_db)):
    rows = db.scalars(select(Event).order_by(Event.seq.desc()).limit(min(limit, 500))).all()
    return [serialize(e) for e in rows]


# ------------------------------------------------------------------ system status
@router.get("/api/system/status")
def system_status(db: Session = Depends(get_db)):
    s = get_settings()
    llm = resolve_llm_provider_name()
    img = resolve_image_provider_name()
    reported = db.get(Setting, "sandbox_status")  # reported by workers, which own the Docker connection
    if reported:
        sandbox_ok, sandbox_msg = bool(reported.value.get("available")), str(reported.value.get("message"))
    else:
        sandbox_ok, sandbox_msg = False, "no worker has reported sandbox status yet"
    recent = utcnow() - timedelta(seconds=max(60, s.lease_seconds * 2))
    workers = db.scalars(select(WorkerHeartbeat).where(WorkerHeartbeat.last_seen >= recent)).all()
    deploy_ok, deploy_msg = ADAPTERS.get(s.deploy_provider, ADAPTERS["local"])().configured()
    issues = []
    if llm == "deterministic":
        issues.append({"severity": "warning", "component": "llm",
                       "message": "No LLM provider configured (set ANTHROPIC_API_KEY or OPENAI_API_KEY). Agents use "
                                  "the deterministic rule-based strategy; outputs are labelled 'deterministic'."})
    if img == "procedural":
        issues.append({"severity": "warning", "component": "images",
                       "message": "No image-generation provider configured (set OPENAI_API_KEY, IMAGE_API_KEY or GEMINI_API_KEY). "
                                  "Assets are rendered procedurally and labelled 'procedural', not AI-generated."})
    if not sandbox_ok:
        issues.append({"severity": "error", "component": "sandbox", "message": sandbox_msg})
    if s.sandbox_mode == "local":
        issues.append({"severity": "warning", "component": "sandbox",
                       "message": "SANDBOX_MODE=local runs generated code as a subprocess without isolation."})
    if not workers:
        issues.append({"severity": "error", "component": "workers", "message": "No active workers. Start one with "
                                                                                 "`python -m gameforge.worker`."})
    if s.deploy_provider != "local" and not deploy_ok:
        issues.append({"severity": "warning", "component": "deploy", "message": f"{s.deploy_provider}: {deploy_msg}"})
    return {
        "llm": {"provider": llm, "model": s.llm_model if llm == "anthropic" else s.openai_llm_model if llm == "openai" else None,
                "configured": llm != "deterministic", "anthropic_key_set": bool(s.anthropic_api_key),
                "openai_key_set": bool(s.openai_api_key)},
        "images": {"provider": img, "model": resolve_image_model(img), "configured": img != "procedural",
                   "gemini_key_set": bool(s.gemini_api_key)},
        "sandbox": {**Sandbox().describe(), "available": sandbox_ok, "message": sandbox_msg},
        "deploy": {"provider": s.deploy_provider, "configured": deploy_ok, "message": deploy_msg,
                   "public": s.deploy_provider != "local" and deploy_ok},
        "storage": {"ok": get_store().ping(), "bucket": s.s3_bucket},
        "workers": [{"id": w.id, "hostname": w.hostname, "concurrency": w.concurrency, "active_tasks": w.active_tasks,
                     "last_seen": w.last_seen.isoformat()} for w in workers],
        "queue": {"ready": db.scalar(select(func.count()).where(Task.status == "ready")) or 0,
                  "running": db.scalar(select(func.count()).where(Task.status == "running")) or 0},
        "issues": issues,
    }


@router.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    by_status = dict(db.execute(select(Project.status, func.count()).group_by(Project.status)).all())
    avg = db.scalar(select(func.avg(func.extract("epoch", Project.completed_at - Project.started_at)))
                    .where(Project.status == "completed", Project.started_at.isnot(None)))
    agent_rows = db.execute(select(Task.agent, Task.status, func.count(),
                                   func.coalesce(func.sum(func.extract("epoch", Task.finished_at - Task.started_at)), 0))
                            .group_by(Task.agent, Task.status)).all()
    agents: dict[str, dict[str, Any]] = {a: {"agent": a, "name": n, "running": 0, "succeeded": 0, "failed": 0,
                                             "busy_seconds": 0.0, "total": 0} for a, n in AGENT_NAMES.items()}
    for agent, status, n, secs in agent_rows:
        if agent not in agents:
            continue
        agents[agent]["total"] += n
        if status in ("running", "succeeded", "failed"):
            agents[agent][status] += n
        agents[agent]["busy_seconds"] += float(secs or 0)
    cost = db.scalar(select(func.coalesce(func.sum(Task.cost_usd), 0.0))) or 0.0
    tokens = db.scalar(select(func.coalesce(func.sum(Task.tokens_in + Task.tokens_out), 0))) or 0
    s = get_settings()
    recent = utcnow() - timedelta(seconds=max(60, s.lease_seconds * 2))
    capacity = db.scalar(select(func.coalesce(func.sum(WorkerHeartbeat.concurrency), 0))
                         .where(WorkerHeartbeat.last_seen >= recent)) or 0
    running = db.scalar(select(func.count()).where(Task.status == "running")) or 0
    return {
        "projects_total": sum(by_status.values()),
        "projects_by_status": by_status,
        "active_jobs": sum(by_status.get(k, 0) for k in ("queued", "running", "awaiting_approval")),
        "completed": by_status.get("completed", 0),
        "failed": by_status.get("failed", 0),
        "avg_generation_seconds": float(avg) if avg else None,
        "agents": list(agents.values()),
        "worker_capacity": int(capacity),
        "running_tasks": running,
        "utilization": (running / capacity) if capacity else 0.0,
        "total_cost_usd": round(float(cost), 4),
        "total_tokens": int(tokens),
        "artifacts_total": db.scalar(select(func.count()).select_from(Artifact)) or 0,
    }


# ------------------------------------------------------------------ agents + settings
@router.get("/api/agents")
def agents(db: Session = Depends(get_db)):
    perms_row = db.get(Setting, "tool_permissions")
    perms = {**DEFAULT_PERMISSIONS, **(perms_row.value if perms_row else {})}
    models_row = db.get(Setting, "agent_models")
    models = models_row.value if models_row else {}
    return {"tools": TOOL_REGISTRY, "agents": [
        {"id": a.id, "name": a.name, "description": a.description, "inputs": a.inputs, "outputs": a.outputs,
         "uses_llm": a.uses_llm, "tools": perms.get(a.id, []), "model": models.get(a.id)} for a in all_agents()]}


SETTING_KEYS = {"agent_models", "tool_permissions", "retry_policy", "budgets", "worker", "templates"}


class SettingUpdate(BaseModel):
    value: dict[str, Any]


@router.get("/api/settings")
def get_settings_api(db: Session = Depends(get_db)):
    rows = {r.key: r.value for r in db.scalars(select(Setting))}
    s = get_settings()
    defaults = {
        "agent_models": {},
        "tool_permissions": DEFAULT_PERMISSIONS,
        "retry_policy": {"max_attempts": {"default": 3}},
        "budgets": {"max_cost_usd_per_task": 3.0, "max_cost_usd_per_project": 5.0, "max_tokens_per_task": 600000,
                    "max_llm_calls_per_task": 16, "max_images_per_task": 24},
        "worker": {"concurrency": s.worker_concurrency},
        "templates": {"game": {"enabled": True, "status": "generic 2D template (Phaser 3 + @gameforge/kit); all "
                                                       "gameplay is generated per game"}},
    }
    return {k: {**defaults[k], **rows.get(k, {})} for k in SETTING_KEYS} | {
        "environment": {"llm_provider": resolve_llm_provider_name(), "llm_model": s.llm_model,
                        "image_provider": resolve_image_provider_name(), "image_model": resolve_image_model(),
                        "sandbox_mode": s.sandbox_mode, "deploy_provider": s.deploy_provider,
                        "max_fix_iterations": s.max_fix_iterations,
                        "secrets": {"ANTHROPIC_API_KEY": bool(s.anthropic_api_key),
                                    "OPENAI_API_KEY": bool(s.openai_api_key), "IMAGE_API_KEY": bool(s.image_api_key),
                                    "GEMINI_API_KEY": bool(s.gemini_api_key),
                                    "VERCEL_TOKEN": bool(s.vercel_token)}}}


@router.put("/api/settings/{key}")
def put_setting(key: str, body: SettingUpdate, db: Session = Depends(get_db)):
    if key not in SETTING_KEYS:
        raise HTTPException(404, "unknown setting")
    if key == "tool_permissions":
        for agent, tools in body.value.items():
            unknown = set(tools) - set(TOOL_REGISTRY)
            if unknown:
                raise HTTPException(422, f"unknown tools for {agent}: {sorted(unknown)}")
    if any(k.lower().endswith(("key", "token", "secret")) for k in body.value):
        raise HTTPException(422, "secrets must be configured via environment variables")
    row = db.get(Setting, key)
    if row:
        row.value = body.value
    else:
        db.add(Setting(key=key, value=body.value))
    return {"key": key, "value": body.value}

