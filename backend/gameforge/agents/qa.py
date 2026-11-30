"""QA & Playtesting agent: static analysis, unit tests, a genre-agnostic Playwright playtest and a visual review.

QA never passes a build just because it compiles. The playtest drives the game with its declared controls and
checks the full flow (menu -> play -> pause -> level complete -> victory / game over). The visual review shows the
screenshots to a multimodal model together with the user's request and the design, and fails the build when it is
not recognisably the requested game. Failures become owner-tagged bug reports that the orchestrator routes back.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from PIL import Image

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.agents.workspace import read_text, ts_errors
from gameforge.config import get_settings
from gameforge.harness.context import AgentContext
from gameforge.sandbox.executor import Sandbox
from gameforge.schemas.game import BugReport, BugReportItem, GameDesign, GameSpec, VisionReview

# Playtest checks are failures of the game code unless they are about the art.
ASSET_CHECKS = {"assets_loaded", "network"}
MINOR_CHECKS = {"performance"}
REVIEW_SHOTS = ["01-menu", "02-play-start", "03-gameplay-a", "04-gameplay-b", "05-gameplay-c", "07-level-complete",
                "08-victory", "09-game-over", "10-mobile"]


def _jpeg(png: bytes, max_side: int = 1024) -> bytes:
    im = Image.open(io.BytesIO(png)).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def missing_requirements(review: VisionReview, expected: int) -> list[str]:
    """Must-haves that are not confirmed on screen or in code. Unreviewed ones count as missing."""
    out = [r for r in review.requirement_checks if not r.strip().upper().startswith(("OK:", "CODE:"))]
    if len(review.requirement_checks) < expected:
        out.append(f"only {len(review.requirement_checks)} of {expected} must-haves were reviewed")
    return out


class QAAgent(BaseAgent):
    id = "qa"
    name = "QA & Playtest"
    description = "Type-checks, unit-tests and playtests the build, reviews screenshots against the request"
    inputs = ["source.zip", "build.zip", "build-manifest.json", "acceptance-criteria.json", "game-spec.json",
              "game-design.json"]
    outputs = ["test-report.json", "bug-report.json", "visual-review.json", "screenshots/*"]

    def run(self, ctx: AgentContext) -> AgentResult:
        bm = ctx.input_json("build-manifest.json")
        criteria = ctx.input_json("acceptance-criteria.json")["criteria"]
        with tempfile.TemporaryDirectory(prefix="gf-qa-") as tmp:
            ws = Path(tmp) / "ws"
            with ctx.tool("filesystem.prepare_qa_workspace", build_version=bm["build_version"]) as rec:
                ws.mkdir()
                zipfile.ZipFile(io.BytesIO(ctx.input_bytes("source.zip"))).extractall(ws)
                zipfile.ZipFile(io.BytesIO(ctx.input_bytes("build.zip"))).extractall(ws / "dist")
                (ws / ".qa").mkdir()
                shutil.copy(Path(get_settings().qa_dir) / "playtest.mjs", ws / ".qa" / "playtest.mjs")
                rec.result = {"files": sum(1 for p in ws.rglob("*") if p.is_file())}
            script = (
                "mkdir -p qa-out; set +e; "
                "node_modules/.bin/tsc --noEmit -p . > qa-out/typecheck.log 2>&1; echo $? > qa-out/typecheck.code; "
                "node_modules/.bin/vitest run --passWithNoTests --reporter=json --outputFile=qa-out/vitest.json "
                "> qa-out/vitest.log 2>&1; echo $? > qa-out/vitest.code; "
                "node .qa/playtest.mjs dist qa-out > qa-out/playtest.log 2>&1; echo $? > qa-out/playtest.code; exit 0"
            )
            out = Path(tmp) / "out"
            ctx.progress(f"Type-check, unit tests and browser playtest of build v{bm['build_version']}")
            with ctx.tool("browser.playtest", build_version=bm["build_version"], runner="playwright/chromium",
                          sandbox=Sandbox().mode) as rec:
                res = Sandbox().run(ws, script, collect=["qa-out"], out_dir=out, timeout=1200)
                rec.result = {"exit_code": res.exit_code, "duration_s": round(res.duration_s, 1),
                              "timed_out": res.timed_out}
            if not res.ok:
                raise RuntimeError(f"QA sandbox failed (exit {res.exit_code}, timeout={res.timed_out}): {res.stdout[-1500:]}")
            return self._evaluate(ctx, out / "qa-out", bm, criteria, res.duration_s)

    # ------------------------------------------------------------------ evaluation
    def _evaluate(self, ctx: AgentContext, qo: Path, bm: dict, criteria: list[dict], duration: float) -> AgentResult:
        bugs: list[BugReportItem] = []
        checks: list[dict] = []

        def bug(check: str, title: str, details: str, owner: str = "gameplay", severity: str = "blocker",
                evidence: list[str] | None = None) -> None:
            bugs.append(BugReportItem(id=f"BUG-{ctx.iteration}-{len(bugs) + 1}", check=check, severity=severity,  # type: ignore[arg-type]
                                      owner_agent=owner, title=title, details=details[:2000],  # type: ignore[arg-type]
                                      evidence=evidence or []))

        # ---------------------------------------------------------- static analysis
        tsc_ok = read_text(qo / "typecheck.code", "1").strip() == "0"
        tsc_log = read_text(qo / "typecheck.log")
        checks.append({"id": "typecheck", "status": "pass" if tsc_ok else "fail", "kind": "static_analysis",
                       "details": "tsc --noEmit (strict) clean" if tsc_ok else tsc_log[-1500:]})
        if not tsc_ok:
            errs = ts_errors(tsc_log)
            bug("typecheck", f"{len(errs) or 'Some'} TypeScript error(s)", "\n".join(errs[:30]) or tsc_log[-1500:])

        # ---------------------------------------------------------- unit tests
        unit = {"passed": 0, "failed": 0, "total": 0, "failures": []}
        try:
            vj = json.loads(read_text(qo / "vitest.json", "{}") or "{}")
            unit.update(passed=vj.get("numPassedTests", 0), failed=vj.get("numFailedTests", 0),
                        total=vj.get("numTotalTests", 0))
            for f in vj.get("testResults", []):
                for a in f.get("assertionResults", []):
                    if a.get("status") == "failed":
                        unit["failures"].append({"file": Path(f.get("name", "")).name, "test": a.get("fullName"),
                                                 "message": " ".join(a.get("failureMessages", []))[:600]})
        except json.JSONDecodeError:
            unit["failed"] = 1
        vitest_ok = read_text(qo / "vitest.code", "1").strip() == "0" and unit["failed"] == 0
        checks.append({"id": "unit_tests", "status": "pass" if vitest_ok else "fail", "kind": "unit_test",
                       "details": f"{unit['passed']}/{unit['total']} tests passed" if unit["total"]
                       else "no unit tests in this game" if vitest_ok else read_text(qo / "vitest.log")[-800:]})
        for f in unit["failures"]:
            bug("unit_tests", f"Unit test failed: {f['test']}", f["message"], evidence=[f"tests/{f['file']}"])
        if not vitest_ok and not unit["failures"]:
            bug("unit_tests", "Unit test run failed", read_text(qo / "vitest.log")[-1500:])

        # ---------------------------------------------------------- playtest
        pt_raw = read_text(qo / "playtest.json")
        if not pt_raw:
            checks.append({"id": "playtest", "status": "fail", "kind": "automated_playtest",
                           "details": "playtest produced no report: " + read_text(qo / "playtest.log")[-1200:]})
            bug("playtest_fatal", "Browser playtest crashed", read_text(qo / "playtest.log")[-1500:])
            pt = {"checks": [], "screenshots": [], "metrics": {}, "consoleErrors": []}
        else:
            pt = json.loads(pt_raw)
        for c in pt["checks"]:
            c["kind"] = "automated_playtest"
            checks.append(c)
            if c["status"] == "pass":
                continue
            severity = "minor" if c["id"] in MINOR_CHECKS or c["status"] == "warn" else "blocker"
            if c["id"] == "assets_loaded":
                bug("assets_loaded", "Assets failed to load", c["details"], "asset_gen",
                    evidence=[f"asset:{k}" for k in c.get("missing", [])])
            elif c["id"] in ASSET_CHECKS:
                bug(c["id"], f"Playtest check failed: {c['id']}", c["details"], "asset_gen", severity)
            elif c["id"] == "no_console_errors":
                bug("no_console_errors", "Uncaught errors in the browser", "\n".join(c.get("errors", []))[:2000]
                    or c["details"])
            else:
                bug(c["id"], f"Playtest check failed: {c['id']}", c["details"], severity=severity)

        # ---------------------------------------------------------- screenshots
        shots: list[dict] = []
        shot_bytes: dict[str, bytes] = {}
        for rel in pt.get("screenshots", []):
            p = qo / rel
            if p.exists():
                data = p.read_bytes()
                a = ctx.publish(f"qa/v{bm['build_version']}/{rel}", data, type="screenshot", provenance="computed",
                                content_type="image/png", meta={"build_version": bm["build_version"]})
                shots.append({"name": rel, "artifact_id": a.id})
                shot_bytes[Path(rel).stem] = data

        # ---------------------------------------------------------- visual review against the request
        review = self._visual_review(ctx, shot_bytes, pt)
        if review is None:
            checks.append({"id": "design_conformance", "status": "fail", "kind": "visual_review",
                           "details": "not reviewed: a build is never passed without checking it against the request"})
            bug("design_conformance", "Build could not be checked against the request",
                "The playtest produced no gameplay screenshots to review.")
        if review is not None:
            ctx.publish("visual-review.json", review, type="report", provenance="ai")
            blocking_issues = [i for i in review.issues if i.severity in ("blocker", "major")]
            missing = missing_requirements(review, len(ctx.input_json("game-spec.json", GameSpec).must_have))
            for m in missing:
                bug("design_conformance", "Requested requirement is missing", m)
            ok = review.matches_request and not blocking_issues and not missing
            checks.append({"id": "design_conformance", "status": "pass" if ok else "fail", "kind": "visual_review",
                           "details": f"{'matches' if review.matches_request else 'DOES NOT match'} the request "
                                      f"(seen as: {review.observed_genre}; quality {review.quality_score}/10). "
                                      f"{review.summary}"})
            if not review.matches_request and not blocking_issues:
                bug("design_conformance", "The build is not the requested game", review.summary)
            for i in review.issues:
                bug("design_conformance", i.title, i.details, "asset_gen" if i.owner == "asset_gen" else "gameplay",
                    i.severity, evidence=[f"asset:{k}" for k in i.asset_keys] if i.owner == "asset_gen" else [])

        # ---------------------------------------------------------- reports
        blocking = [b for b in bugs if b.severity in ("blocker", "major")]
        verdict = "pass" if not blocking else "fail"
        status_by_check = {c["id"]: c["status"] for c in checks}
        acceptance = [{**cr, "result": status_by_check.get(cr["check"], "not_run")} for cr in criteria]
        report = {
            "build_version": bm["build_version"], "iteration": ctx.iteration, "verdict": verdict,
            "summary": {"checks": len(checks), "passed": sum(c["status"] == "pass" for c in checks),
                        "failed": sum(c["status"] == "fail" for c in checks),
                        "warnings": sum(c["status"] == "warn" for c in checks), "bugs": len(bugs),
                        "blocking_bugs": len(blocking)},
            "unit_tests": unit, "checks": checks, "acceptance_criteria": acceptance,
            "visual_review": review.model_dump() if review else None,
            "controls": pt.get("controls"), "metrics": {**pt.get("metrics", {}), "sandbox_duration_s": round(duration, 1)},
            "console_errors": pt.get("consoleErrors", [])[:50], "screenshots": shots,
            "playtest_log_tail": read_text(qo / "playtest.log")[-4000:],
        }
        ctx.publish("test-report.json", report, type="report", provenance="computed",
                    validation_status="valid" if verdict == "pass" else "invalid")
        br = ctx.publish("bug-report.json", BugReport(iteration=ctx.iteration, bugs=bugs), type="report",
                         provenance="computed")
        s = report["summary"]
        summary = (f"QA {verdict.upper()} on build v{bm['build_version']}: {s['passed']}/{s['checks']} checks passed"
                   + (f", visual review {review.quality_score}/10" if review else "")
                   + f", {len(blocking)} blocking bug(s)")
        ctx.log(summary, "info" if verdict == "pass" else "warning")
        return AgentResult(summary=summary, verdict=verdict, needs_fix=verdict == "fail",
                           bugs=[b.model_dump() for b in blocking], bug_report_artifact_id=br.id,
                           data={"build_version": bm["build_version"], "qa_summary": s})

    def _visual_review(self, ctx: AgentContext, shots: dict[str, bytes], pt: dict) -> VisionReview | None:
        if not ctx.has_llm:
            return None
        names = [n for n in REVIEW_SHOTS if n in shots]
        gameplay = [n for n in names if "gameplay" in n or "play-start" in n]
        if not gameplay:
            ctx.log("visual review skipped: no gameplay screenshots (the playtest did not reach gameplay)", "warning")
            return None
        spec = ctx.input_json("game-spec.json", GameSpec)
        design = ctx.input_json("game-design.json", GameDesign)
        images = [("image/jpeg", _jpeg(shots[n])) for n in names]
        ctx.progress(f"Visual review of {len(images)} screenshots against the request")
        prompt = (
            f"User's original request:\n\"\"\"{ctx.project['request']}\"\"\"\n\n"
            f"Specification summary: genre={spec.genre}; perspective={spec.perspective}; theme={spec.theme}; "
            f"core loop: {spec.core_loop}\nMust-have requirements:\n" + "\n".join(f"- {m}" for m in spec.must_have)
            + "\n\nDesigned entities: " + "; ".join(f"{e.name} ({e.role})" for e in design.entities)
            + f"\nDeclared controls: {pt.get('controls')}\n"
            f"Automated playtest results: " + "; ".join(f"{c['id']}={c['status']}" for c in pt.get("checks", []))
            + "\n\nThe attached screenshots, in order, are: " + ", ".join(names) + " (captured by an automated bot "
            "playing with the declared controls; 'mobile' is a phone-sized viewport).\n\n"
            "The game's complete source follows. For each must-have, report OK when the screenshots show it, CODE when "
            "they do not but the source really implements it and it is reachable in play, otherwise MISSING.\n"
            + "\n".join(f"### {f['path']}\n{f['content']}" for f in ctx.input_json("game-code.json")["files"]) + "\n\n"
            "Judge whether this is recognisably the game the user asked for. Check genre, perspective, the core "
            "mechanic, the player character and key entities, the setting/art style, and each must-have "
            "requirement as far as screenshots can show it. Also flag serious presentation problems: unreadable or "
            "overlapping HUD/text, sprites with leftover backgrounds or wrong scale, mostly empty or broken screens, "
            "art that contradicts the theme. Flat pure magenta (#FF00FF) areas are leftover backdrop from failed background "
            "removal: report them as a 'major' asset_gen issue naming the asset. A bot playing randomly will not show expert play; judge what the game "
            "*is*, not how well the bot played. Mark issues 'blocker'/'major' only when the game is clearly wrong or "
            "broken; use 'minor' for polish. owner='asset_gen' only when an image asset itself is wrong (give its "
            "asset_keys from: " + ", ".join(a.key for a in design.assets) + "); otherwise owner='gameplay'."
        )
        try:
            return ctx.llm_structured(
                self.SYSTEM_PREAMBLE + " You are a strict QA lead reviewing a build against the client's request.",
                prompt, VisionReview, effort="medium", max_tokens=6000, images=images)
        except Exception as exc:  # noqa: BLE001 - a failed review must not hide playtest results
            ctx.log(f"visual review failed: {exc}", "warning")
            raise
