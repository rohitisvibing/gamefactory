"""Deployment adapters. A deployment is only reported as public when it was verified as reachable."""

from __future__ import annotations

import base64
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import httpx

from gameforge.config import get_settings
from gameforge.storage.s3 import get_store


@dataclass
class DeployFile:
    path: str
    data: bytes
    content_type: str


@dataclass
class DeployResult:
    provider: str
    status: str  # succeeded | failed | skipped
    url: str | None
    is_public: bool
    details: dict = field(default_factory=dict)


class DeploymentAdapter(ABC):
    name: str

    @abstractmethod
    def configured(self) -> tuple[bool, str]: ...

    @abstractmethod
    def deploy(self, project_id: str, version: int, slug: str, files: list[DeployFile]) -> DeployResult: ...


class LocalPreviewAdapter(DeploymentAdapter):
    """Serves the build from object storage through the GameForge API. Not a public deployment."""

    name = "local_preview"

    def configured(self) -> tuple[bool, str]:
        return True, "always available"

    def deploy(self, project_id, version, slug, files):  # type: ignore[override]
        s = get_settings()
        store = get_store()
        prefix = f"builds/{project_id}/v{version}"
        missing = [f.path for f in files if not store.exists(f"{prefix}/{f.path}")]
        for f in files:
            if f.path in missing:
                store.put(f"{prefix}/{f.path}", f.data, f.content_type)
        url = f"{s.public_api_url.rstrip('/')}/play/{project_id}/{version}/index.html"
        return DeployResult(self.name, "succeeded", url, False,
                            {"note": "Local preview served by the GameForge API; not publicly deployed.",
                             "storage_prefix": prefix, "files": len(files)})


class S3StaticAdapter(DeploymentAdapter):
    name = "s3_static"

    def configured(self) -> tuple[bool, str]:
        s = get_settings()
        if not s.deploy_s3_bucket:
            return False, "DEPLOY_S3_BUCKET not set"
        if not s.deploy_s3_public_base_url:
            return False, "DEPLOY_S3_PUBLIC_BASE_URL not set"
        return True, "ok"

    def deploy(self, project_id, version, slug, files):  # type: ignore[override]
        s = get_settings()
        ok, why = self.configured()
        if not ok:
            return DeployResult(self.name, "skipped", None, False, {"reason": why})
        store = get_store()
        prefix = f"games/{slug}/v{version}"
        try:
            store.ensure_bucket(s.deploy_s3_bucket)
            for f in files:
                store.put(f"{prefix}/{f.path}", f.data, f.content_type, bucket=s.deploy_s3_bucket)
        except Exception as exc:  # noqa: BLE001
            return DeployResult(self.name, "failed", None, False, {"error": str(exc)})
        url = f"{s.deploy_s3_public_base_url.rstrip('/')}/{prefix}/index.html"
        try:
            r = httpx.get(url, timeout=20)
            reachable = r.status_code == 200
        except httpx.HTTPError as exc:
            reachable = False
            r = None
            err = str(exc)
        details = {"bucket": s.deploy_s3_bucket, "prefix": prefix,
                   "verify_status": r.status_code if r is not None else None}
        if not reachable:
            details["error"] = "uploaded but public URL is not reachable" + (f": {err}" if r is None else "")
            return DeployResult(self.name, "failed", url, False, details)
        return DeployResult(self.name, "succeeded", url, True, details)


class VercelAdapter(DeploymentAdapter):
    name = "vercel"
    API = "https://api.vercel.com"

    def configured(self) -> tuple[bool, str]:
        return (True, "ok") if get_settings().vercel_token else (False, "VERCEL_TOKEN not set")

    def deploy(self, project_id, version, slug, files):  # type: ignore[override]
        s = get_settings()
        if not s.vercel_token:
            return DeployResult(self.name, "skipped", None, False, {"reason": "VERCEL_TOKEN not set"})
        params = {"teamId": s.vercel_team_id} if s.vercel_team_id else {}
        headers = {"Authorization": f"Bearer {s.vercel_token}"}
        body = {
            "name": f"gameforge-{slug}"[:90],
            "files": [{"file": f.path, "data": base64.b64encode(f.data).decode(), "encoding": "base64"} for f in files],
            "projectSettings": {"framework": None, "buildCommand": None, "outputDirectory": None,
                                "installCommand": None},
            "target": "production",
            "meta": {"gameforgeProject": project_id, "buildVersion": str(version)},
        }
        try:
            r = httpx.post(f"{self.API}/v13/deployments", params=params, headers=headers, json=body, timeout=120)
            if r.status_code >= 400:
                return DeployResult(self.name, "failed", None, False, {"error": r.text[:800], "status": r.status_code})
            dep = r.json()
            dep_id = dep["id"]
            state = dep.get("readyState")
            deadline = time.time() + 300
            while state not in ("READY", "ERROR", "CANCELED") and time.time() < deadline:
                time.sleep(4)
                dep = httpx.get(f"{self.API}/v13/deployments/{dep_id}", params=params, headers=headers, timeout=30).json()
                state = dep.get("readyState")
            url = f"https://{dep.get('alias', [None])[0] or dep['url']}" if dep.get("url") else None
            if state != "READY":
                return DeployResult(self.name, "failed", url, False, {"state": state, "id": dep_id})
            probe = httpx.get(url, timeout=30, follow_redirects=True) if url else None
            public = bool(probe is not None and probe.status_code == 200)
            details = {"id": dep_id, "state": state, "probe_status": probe.status_code if probe is not None else None}
            if not public:
                details["note"] = "deployment READY but not publicly reachable (deployment protection may be enabled)"
            return DeployResult(self.name, "succeeded", url, public, details)
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            return DeployResult(self.name, "failed", None, False, {"error": str(exc)})


ADAPTERS: dict[str, type[DeploymentAdapter]] = {"local": LocalPreviewAdapter, "s3": S3StaticAdapter,
                                                 "vercel": VercelAdapter}


def configured_adapters() -> list[DeploymentAdapter]:
    """Local preview always runs; the configured public provider (if any) runs in addition."""
    s = get_settings()
    out: list[DeploymentAdapter] = [LocalPreviewAdapter()]
    if s.deploy_provider in ADAPTERS and s.deploy_provider != "local":
        out.append(ADAPTERS[s.deploy_provider]())
    return out
