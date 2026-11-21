"""Assembly agent: template + runtime + generated modules + assets -> type-checked Vite production build."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.config import get_settings
from gameforge.harness.context import AgentContext
from gameforge.ids import utcnow
from gameforge.sandbox.executor import Sandbox
from gameforge.schemas.game import ArtDirection, GameSpec, LevelSet, MechanicsConfig
from gameforge.storage.s3 import get_store

TEXT_EXT = {".ts", ".json", ".html", ".md", ".css", ".mjs", ".js"}
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def zip_dir(root: Path, exclude: tuple[str, ...] = ("node_modules", "dist", ".gf")) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root)
            if p.is_file() and not any(part in exclude for part in rel.parts):
                z.write(p, str(rel))
    return buf.getvalue()


def classify_ts_errors(log: str) -> list[dict]:
    bugs: list[dict] = []
    for i, line in enumerate(l for l in ANSI.sub("", log).splitlines() if "error TS" in l):
        m = re.match(r"(?P<file>[^\s(]+)\((?P<line>\d+),\d+\): error (?P<code>TS\d+): (?P<msg>.*)", line.strip())
        file = m.group("file") if m else "unknown"
        owner = "mechanics" if "generated/hooks" in file else "levels" if "generated/levels" in file else "assembly"
        bugs.append({"id": f"TS{i + 1}", "check": "typecheck", "severity": "blocker", "owner_agent": owner,
                     "title": f"Type error in {file}", "details": line.strip()[:500], "evidence": [file]})
    return bugs


def git(repo: Path, *args: str) -> str:
    env = {"GIT_AUTHOR_NAME": "GameForge Assembly Agent", "GIT_AUTHOR_EMAIL": "assembly@gameforge.local",
           "GIT_COMMITTER_NAME": "GameForge Assembly Agent", "GIT_COMMITTER_EMAIL": "assembly@gameforge.local",
           "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}
    return subprocess.run(["git", *args], cwd=repo, env=env, capture_output=True, text=True, check=True).stdout.strip()


class AssemblyAgent(BaseAgent):
    id = "assembly"
    name = "Assembly"
    description = "Integrates assets, mechanics, levels and UI into a playable production build"
    inputs = ["game-spec.json", "art-direction.json", "mechanics-config.json", "hooks.ts", "levels.json",
              "asset-manifest.json"]
    outputs = ["source.zip", "source/*", "build.zip", "build-manifest.json"]
    uses_llm = False

    def run(self, ctx: AgentContext) -> AgentResult:
        s = get_settings()
        spec = ctx.input_json("game-spec.json", GameSpec)
        art = ctx.input_json("art-direction.json", ArtDirection)
        mech = ctx.input_json("mechanics-config.json", MechanicsConfig)
        levels = ctx.input_json("levels.json", LevelSet)
        hooks = ctx.input_bytes("hooks.ts").decode()
        manifest = ctx.input_json("asset-manifest.json")
        from gameforge.harness.artifacts import latest

        prev_source = latest(ctx.project_id, "source.zip")  # published on every attempt, incl. failed builds
        build_version = (prev_source.meta.get("build_version", prev_source.version) + 1) if prev_source else 1
        template = ctx.project.get("template") or "bubble_pop"
        tdir = Path(s.templates_dir) / template.replace("_", "-")

        # ------------------------------------------------------------ workspace
        ws = ctx.workspace / f"build-v{build_version}"
        if ws.exists():
            shutil.rmtree(ws)
        with ctx.tool("filesystem.write_tree", template=str(tdir.name), dest=str(ws.name)) as rec:
            shutil.copytree(tdir, ws, ignore=shutil.ignore_patterns("node_modules", "dist", "generated"))
            shutil.copytree(Path(s.runtime_dir) / "src", ws / "src" / "runtime")
            (ws / "tests" / "runtime").mkdir(parents=True, exist_ok=True)
            for t in (Path(s.runtime_dir) / "tests").glob("*.test.ts"):
                shutil.copy(t, ws / "tests" / "runtime" / t.name)
            gen = ws / "src" / "generated"
            gen.mkdir(parents=True, exist_ok=True)
            assets_dir = ws / "public" / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            items = [a for a in manifest["assets"] if a["kind"] not in ("bubble",) or not manifest["spritesheets"]]
            for a in manifest["assets"]:
                (assets_dir / a["file"]).write_bytes(ctx.input_bytes(f"assets/{a['file']}"))
            for sh in manifest["spritesheets"]:
                (assets_dir / sh["file"]).write_bytes(ctx.input_bytes(f"assets/{sh['file']}"))
            game_config = {
                "meta": {"title": spec.title, "project_id": ctx.project_id, "build_version": build_version,
                         "template": template, "generated_at": utcnow().isoformat(),
                         "asset_provenance": manifest.get("provenance", "unknown"), "strategy": ctx.strategy},
                "spec": {"title": spec.title, "pitch": spec.pitch, "theme": spec.theme, "controls": spec.controls,
                         "level_count": spec.level_count, "difficulty": spec.difficulty},
                "art": {"palette": art.palette.model_dump(), "font_family": art.font_family, "motifs": art.motifs},
                "assets": {"base_path": "assets/",
                           "items": [{k: a[k] for k in ("key", "file", "kind", "width", "height", "provenance")}
                                     for a in items],
                           "spritesheets": manifest["spritesheets"]},
                "mechanics": mech.model_dump(mode="json"),
            }
            (gen / "game.json").write_text(json.dumps(game_config, indent=2))
            (gen / "levels.json").write_text(levels.model_dump_json(indent=2))
            (gen / "hooks.ts").write_text(hooks)
            html = (ws / "index.html").read_text().replace("%GAME_TITLE%", spec.title.replace("<", ""))
            (ws / "index.html").write_text(html)
            (ws / "README.md").write_text(
                f"# {spec.title}\n\n{spec.pitch}\n\nGenerated by GameForge (template `{template}`, build v{build_version}).\n\n"
                "```bash\nnpm install\nnpm run dev      # local dev server\nnpm test         # unit + level tests\n"
                "npm run build    # production build in dist/\n```\n\n"
                "- `src/runtime/` — @gameforge/runtime (Phaser 3 framework + bubble-pop plugin)\n"
                "- `src/generated/` — agent-generated config, levels and gameplay hooks\n"
                "- `public/assets/` — generated art\n")
            rec.result = {"files": sum(1 for _ in ws.rglob("*") if _.is_file()), "assets": len(manifest["assets"])}

        # ------------------------------------------------------------ integration validation
        problems = []
        if len(levels.levels) != spec.level_count:
            problems.append(f"levels.json has {len(levels.levels)} levels, spec requires {spec.level_count}")
        missing = [a["file"] for a in manifest["assets"] if not (ws / "public/assets" / a["file"]).exists()]
        if missing:
            problems.append(f"missing asset files: {missing}")
        if problems:
            ctx.log("integration problems: " + "; ".join(problems), "warning")

        # ------------------------------------------------------------ type-check + build in sandbox
        ctx.progress(f"Type-checking and building v{build_version} in sandbox")
        script = ("mkdir -p .gf; set +e; node_modules/.bin/tsc --noEmit -p . > .gf/tsc.log 2>&1; echo $? > .gf/tsc.code; "
                  "node_modules/.bin/vite build > .gf/build.log 2>&1; echo $? > .gf/build.code; exit 0")
        out_dir = ctx.workspace / f"build-v{build_version}-out"
        if out_dir.exists():
            shutil.rmtree(out_dir)
        with ctx.tool("code_executor.run", command="tsc --noEmit && vite build", sandbox=Sandbox().mode) as rec:
            res = Sandbox().run(ws, script, collect=[".gf", "dist"], out_dir=out_dir, timeout=600)
            rec.result = {"exit_code": res.exit_code, "duration_s": round(res.duration_s, 1), "timed_out": res.timed_out,
                          "isolation": res.isolation}
        if not res.ok:
            raise RuntimeError(f"sandbox run failed (exit {res.exit_code}, timed_out={res.timed_out}): {res.stdout[-2000:]}")
        gfd = out_dir / ".gf"
        tsc_code = int((gfd / "tsc.code").read_text().strip() or 1) if (gfd / "tsc.code").exists() else 1
        build_code = int((gfd / "build.code").read_text().strip() or 1) if (gfd / "build.code").exists() else 1
        tsc_log = ANSI.sub("", (gfd / "tsc.log").read_text()) if (gfd / "tsc.log").exists() else ""
        build_log = ANSI.sub("", (gfd / "build.log").read_text()) if (gfd / "build.log").exists() else ""
        ctx.publish("build-logs/typecheck.log", tsc_log or "(no output)", type="report", provenance="build",
                    content_type="text/plain; charset=utf-8", validation_status="valid" if tsc_code == 0 else "invalid")
        ctx.publish("build-logs/vite-build.log", build_log or "(no output)", type="report", provenance="build",
                    content_type="text/plain; charset=utf-8", validation_status="valid" if build_code == 0 else "invalid")

        # Always publish the source so failures can be inspected.
        source_zip = zip_dir(ws)
        ctx.publish("source.zip", source_zip, type="archive", provenance="build", content_type="application/zip",
                    meta={"build_version": build_version})
        for p in sorted(ws.rglob("*")):
            rel = p.relative_to(ws)
            if p.is_file() and p.suffix in TEXT_EXT and "node_modules" not in rel.parts and rel.parts[0] != ".gf" \
                    and not str(rel).startswith("src/runtime/") and not str(rel).startswith("tests/runtime/"):
                ctx.publish(f"source/{rel}", p.read_bytes(), type="code", provenance="build")
        commit = self._git_commit(ctx, ws, build_version)

        if tsc_code != 0:
            bugs = classify_ts_errors(tsc_log) or [{
                "id": "TS0", "check": "typecheck", "severity": "blocker", "owner_agent": "assembly",
                "title": "Type-check failed", "details": tsc_log[-800:], "evidence": []}]
            ctx.log(f"type-check failed with {len(bugs)} error(s); routing to owners", "warning")
            return AgentResult(summary=f"Build v{build_version} failed type-check ({len(bugs)} errors)",
                               verdict="build_failed", needs_fix=True, bugs=bugs,
                               data={"build_version": build_version, "commit": commit})
        if build_code != 0 or not (out_dir / "dist" / "index.html").exists():
            raise RuntimeError(f"vite build failed: {build_log[-3000:]}")

        # ------------------------------------------------------------ publish build
        dist = out_dir / "dist"
        store = get_store()
        prefix = f"builds/{ctx.project_id}/v{build_version}"
        files = []
        with ctx.tool("artifacts.upload_build", prefix=prefix) as rec:
            for p in sorted(dist.rglob("*")):
                if p.is_file():
                    rel = str(p.relative_to(dist))
                    from gameforge.harness.artifacts import guess_type

                    ct = guess_type(rel)
                    store.put(f"{prefix}/{rel}", p.read_bytes(), ct)
                    files.append({"path": rel, "size": p.stat().st_size, "content_type": ct})
            rec.result = {"files": len(files), "bytes": sum(f["size"] for f in files)}
        build_zip = zip_dir(dist, exclude=())
        ctx.publish("build.zip", build_zip, type="build", provenance="build", content_type="application/zip",
                    meta={"build_version": build_version, "storage_prefix": prefix})
        bm = {"build_version": build_version, "template": template, "storage_prefix": prefix, "files": files,
              "total_bytes": sum(f["size"] for f in files), "commit": commit, "iteration": ctx.iteration,
              "entry": "index.html", "integration_warnings": problems, "sandbox": res.isolation,
              "toolchain": {"phaser": "3.90.0", "vite": "7.3.8", "typescript": "5.9.3"}}
        ctx.publish("build-manifest.json", bm, type="build", provenance="build")
        return AgentResult(summary=f"Build v{build_version}: {len(files)} files, {bm['total_bytes'] // 1024} KB, "
                                   f"type-check clean" + (f", commit {commit[:8]}" if commit else ""),
                           verdict="built", data={"build_version": build_version, "commit": commit})

    def _git_commit(self, ctx: AgentContext, ws: Path, version: int) -> str | None:
        repo = ctx.workspace / "repo"
        try:
            with ctx.tool("git.commit", repo="repo", version=version) as rec:
                if not (repo / ".git").exists():
                    repo.mkdir(parents=True, exist_ok=True)
                    git(repo, "init", "-q", "-b", "main")
                for child in repo.iterdir():
                    if child.name != ".git":
                        shutil.rmtree(child) if child.is_dir() else child.unlink()
                for p in ws.iterdir():
                    if p.name in ("node_modules", "dist", ".gf"):
                        continue
                    (shutil.copytree(p, repo / p.name) if p.is_dir() else shutil.copy2(p, repo / p.name))
                (repo / ".gitignore").write_text("node_modules/\ndist/\n")
                git(repo, "add", "-A")
                status = git(repo, "status", "--porcelain")
                if status:
                    git(repo, "commit", "-q", "-m", f"Build v{version} (iteration {ctx.iteration})")
                sha = git(repo, "rev-parse", "HEAD")
                rec.result = {"commit": sha, "changed": bool(status)}
                return sha
        except Exception as exc:  # noqa: BLE001 - versioning must not break the build
            ctx.log(f"git commit failed: {exc}", "warning")
            return None
