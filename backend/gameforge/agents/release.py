"""Release agent: verifies QA approval, packages artifacts, deploys and records the outcome honestly."""

from __future__ import annotations

import io
import re
import zipfile

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.db.models import Release
from gameforge.db.session import session_scope
from gameforge.events import bus
from gameforge.harness.context import AgentContext, NonRetryableError
from gameforge.ids import new_id, utcnow
from gameforge.tools.deploy.adapters import DeployFile, configured_adapters


class ReleaseAgent(BaseAgent):
    id = "release"
    name = "Release"
    description = "Packages the QA-approved build and publishes it"
    inputs = ["test-report.json", "build-manifest.json", "build.zip", "source.zip", "game-spec.json"]
    outputs = ["release-bundle.zip", "release-notes.md", "release-summary.json"]
    uses_llm = False

    def run(self, ctx: AgentContext) -> AgentResult:
        report = ctx.input_json("test-report.json")
        bm = ctx.input_json("build-manifest.json")
        spec = ctx.input_json("game-spec.json")
        if report.get("verdict") != "pass":
            raise NonRetryableError("refusing to release: latest QA verdict is not 'pass'")
        if report.get("build_version") != bm["build_version"]:
            raise NonRetryableError(f"QA report is for build v{report.get('build_version')} but latest build is "
                                    f"v{bm['build_version']}")
        version = bm["build_version"]
        build_zip = ctx.input_bytes("build.zip")
        files: list[DeployFile] = []
        with zipfile.ZipFile(io.BytesIO(build_zip)) as z:
            for name in z.namelist():
                if not name.endswith("/"):
                    ct = next((f["content_type"] for f in bm["files"] if f["path"] == name), "application/octet-stream")
                    files.append(DeployFile(name, z.read(name), ct))
        bundle = io.BytesIO()
        with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("build.zip", build_zip)
            z.writestr("source.zip", ctx.input_bytes("source.zip"))
            z.writestr("test-report.json", ctx.input_bytes("test-report.json"))
            z.writestr("build-manifest.json", ctx.input_bytes("build-manifest.json"))
        ctx.publish("release-bundle.zip", bundle.getvalue(), type="archive", provenance="build",
                    content_type="application/zip", meta={"build_version": version})

        slug = re.sub(r"[^a-z0-9-]+", "-", f"{spec['title']}-{ctx.project_id[-6:]}".lower()).strip("-")
        results = []
        for adapter in configured_adapters():
            with ctx.tool(f"deploy.{adapter.name}", version=version, files=len(files)) as rec:
                res = adapter.deploy(ctx.project_id, version, slug, files)
                rec.result = {"status": res.status, "url": res.url, "is_public": res.is_public}
            results.append(res)
            with session_scope() as s:
                s.add(Release(id=new_id("rel"), project_id=ctx.project_id, task_id=ctx.task_id, build_version=version,
                              provider=res.provider, status=res.status, is_public=res.is_public, url=res.url,
                              details=res.details, created_at=utcnow()))
                bus.emit(s, bus.DEPLOY_RESULT, ctx.project_id,
                         {"provider": res.provider, "status": res.status, "url": res.url, "is_public": res.is_public,
                          "build_version": version}, task_id=ctx.task_id, agent=self.id)
            ctx.log(f"deploy {res.provider}: {res.status} {res.url or ''} public={res.is_public}",
                    "info" if res.status == "succeeded" else "warning")
        local = next(r for r in results if r.provider == "local_preview")
        public = next((r for r in results if r.is_public and r.status == "succeeded"), None)
        qa = report["summary"]
        notes = (f"# {spec['title']} — release v{version}\n\n{spec['pitch']}\n\n"
                 f"- **Play (local preview):** {local.url}\n"
                 + (f"- **Public URL:** {public.url}\n" if public else
                    "- **Public deployment:** none (only a local preview exists)\n")
                 + f"- **QA:** {qa['passed']}/{qa['checks']} checks passed, "
                 f"{report['unit_tests']['passed']}/{report['unit_tests']['total']} unit tests, "
                 f"{qa['warnings']} warning(s)\n"
                 f"- **Build:** {len(bm['files'])} files, {bm['total_bytes'] // 1024} KB, commit {bm.get('commit') or 'n/a'}\n"
                 f"- **Fix iterations:** {ctx.project['fix_iteration']}\n\n## Deployments\n"
                 + "\n".join(f"- {r.provider}: **{r.status}** {r.url or ''} {'(public)' if r.is_public else '(not public)'}"
                             + (f" — {r.details.get('error') or r.details.get('reason') or r.details.get('note', '')}"
                                if r.details else "") for r in results))
        ctx.publish("release-notes.md", notes, type="report", provenance="computed",
                    content_type="text/markdown; charset=utf-8")
        summary = {"build_version": version, "play_url": local.url, "public_url": public.url if public else None,
                   "deployments": [{"provider": r.provider, "status": r.status, "url": r.url, "is_public": r.is_public,
                                    "details": r.details} for r in results], "qa": qa}
        ctx.publish("release-summary.json", summary, type="report", provenance="computed")
        return AgentResult(
            summary=f"Released v{version}: local preview ready" + (f"; public at {public.url}" if public else
                                                                   "; no public deployment"),
            data={"project_summary": {"play_url": local.url, "public_url": public.url if public else None,
                                      "build_version": version, "qa": qa}})
