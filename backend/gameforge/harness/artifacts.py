"""Shared, versioned artifact store (metadata in Postgres, content in S3)."""

from __future__ import annotations

import hashlib
import json
import mimetypes
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from gameforge.db.models import Artifact
from gameforge.db.session import session_scope
from gameforge.events import bus
from gameforge.ids import new_id, utcnow
from gameforge.storage.s3 import get_store


def guess_type(name: str) -> str:
    if name.endswith(".ts"):
        return "text/plain; charset=utf-8"
    if name.endswith(".md"):
        return "text/markdown; charset=utf-8"
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def serialize_artifact(a: Artifact) -> dict[str, Any]:
    return {
        "id": a.id, "project_id": a.project_id, "task_id": a.task_id, "agent": a.agent, "type": a.type,
        "name": a.name, "version": a.version, "storage_key": a.storage_key, "content_type": a.content_type,
        "size": a.size, "sha256": a.sha256, "validation_status": a.validation_status,
        "validation_notes": a.validation_notes, "provenance": a.provenance, "metadata": a.meta,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def publish(*, project_id: str, task_id: str | None, agent: str, name: str, data: bytes | str | dict | list | BaseModel,
            type: str, provenance: str, content_type: str | None = None, validation_status: str = "valid",
            validation_notes: list[str] | None = None, meta: dict[str, Any] | None = None) -> Artifact:
    if isinstance(data, BaseModel):
        data = data.model_dump(mode="json")
    if isinstance(data, (dict, list)):
        raw = json.dumps(data, indent=2).encode()
        content_type = content_type or "application/json"
    elif isinstance(data, str):
        raw = data.encode()
    else:
        raw = data
    content_type = content_type or guess_type(name)
    digest = hashlib.sha256(raw).hexdigest()
    store = get_store()
    for _ in range(5):  # optimistic versioning; unique (project, name, version) guards races
        with session_scope() as s:
            current = s.scalar(select(func.max(Artifact.version)).where(Artifact.project_id == project_id,
                                                                         Artifact.name == name)) or 0
            version = current + 1
            key = f"projects/{project_id}/artifacts/{name}@v{version}"
            store.put(key, raw, content_type)
            a = Artifact(id=new_id("art"), project_id=project_id, task_id=task_id, agent=agent, type=type, name=name,
                         version=version, storage_key=key, content_type=content_type, size=len(raw), sha256=digest,
                         validation_status=validation_status, validation_notes=validation_notes or [],
                         provenance=provenance, meta=meta or {}, created_at=utcnow())
            s.add(a)
            try:
                s.flush()
            except IntegrityError:
                s.rollback()
                continue
            bus.emit(s, bus.ARTIFACT_CREATED, project_id,
                     {"artifact_id": a.id, "name": name, "type": type, "version": version, "provenance": provenance,
                      "size": len(raw), "validation_status": validation_status},
                     task_id=task_id, agent=agent)
            s.expunge(a)
            return a
    raise RuntimeError(f"could not allocate a version for artifact {name}")


def latest(project_id: str, name: str) -> Artifact | None:
    with session_scope() as s:
        a = s.scalars(select(Artifact).where(Artifact.project_id == project_id, Artifact.name == name)
                      .order_by(Artifact.version.desc()).limit(1)).first()
        if a:
            s.expunge(a)
        return a


def latest_with_prefix(project_id: str, prefix: str) -> list[Artifact]:
    with session_scope() as s:
        rows = s.scalars(select(Artifact).where(Artifact.project_id == project_id, Artifact.name.startswith(prefix))
                         .order_by(Artifact.name, Artifact.version.desc())).all()
        out: dict[str, Artifact] = {}
        for a in rows:
            out.setdefault(a.name, a)
        for a in out.values():
            s.expunge(a)
        return list(out.values())


def get(artifact_id: str) -> Artifact | None:
    with session_scope() as s:
        a = s.get(Artifact, artifact_id)
        if a:
            s.expunge(a)
        return a


def read_bytes(a: Artifact) -> bytes:
    return get_store().get(a.storage_key)


def read_json(a: Artifact) -> Any:
    return json.loads(read_bytes(a))
