"""QA & Playtesting agent: static analysis, unit tests and a Playwright browser playtest in the sandbox.

QA never passes a build just because it compiles: the verdict is derived from the playtest checks
and acceptance criteria. Failures become owner-tagged bug reports that the orchestrator routes back.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.config import get_settings
from gameforge.harness.context import AgentContext
from gameforge.sandbox.executor import Sandbox
from gameforge.schemas.game import BugReport, BugReportItem

ANSI = re.compile(r"\x1b\[[0-9;]*m")

CHECK_OWNERS = {
    "boot": "assembly", "assets_loaded": "asset_gen", "menu_start": "assembly", "input_fires": "mechanics",
    "cluster_pop": "mechanics", "score_increases": "mechanics", "level_complete": "levels",
    "level_transition": "assembly", "pause_resume": "assembly", "game_over": "mechanics", "victory": "assembly",
    "all_levels_load": "levels", "no_console_errors": "assembly", "playtest_fatal": "assembly",
    "bot_levels": "levels", "performance": "assembly",
}
MINOR_CHECKS = {"bot_levels", "performance"}


def _read(p: Path, default: str = "") -> str:
    return ANSI.sub("", p.read_text(errors="replace")) if p.exists() else default


class QAAgent(BaseAgent):
    id = "qa"
    name = "QA & Playtest"
    description = "Runs static analysis, unit tests and browser playtests; files bug reports"
    inputs = ["source.zip", "build.zip", "build-manifest.json", "acceptance-criteria.json"]
    outputs = ["test-report.json", "bug-report.json", "screenshots/*"]
    uses_llm = False

    def run(self, ctx: AgentContext) -> AgentResult:
        s = get_settings()
        bm = ctx.input_json("build-manifest.json")
        criteria = ctx.input_json("acceptance-criteria.json")["criteria"]
        with tempfile.TemporaryDirectory(prefix="gf-qa-") as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            with ctx.tool("filesystem.prepare_qa_workspace", build_version=bm["build_version"]) as rec:
                zipfile.ZipFile(io.BytesIO(ctx.input_bytes("source.zip"))).extractall(ws)
                zipfile.ZipFile(io.BytesIO(ctx.input_bytes("build.zip"))).extractall(ws / "dist")
                (ws / ".qa").mkdir()
                shutil.copy(Path(s.qa_dir) / "playtest.mjs", ws / ".qa" / "playtest.mjs")
                rec.result = {"files": sum(1 for p in ws.rglob("*") if p.is_file())}
            script = (
                "mkdir -p qa-out; set +e; "
                "node_modules/.bin/tsc --noEmit -p . > qa-out/typecheck.log 2>&1; echo $? > qa-out/typecheck.code; "
                "node_modules/.bin/vitest run --reporter=json --outputFile=qa-out/vitest.json > qa-out/vitest.log 2>&1; "
                "echo $? > qa-out/vitest.code; "
                "node .qa/playtest.mjs dist qa-out > qa-out/playtest.log 2>&1; echo $? > qa-out/playtest.code; exit 0"
            )
            out = Path(tmp) / "out"
            ctx.progress(f"Running static analysis, unit tests and browser playtest on build v{bm['build_version']}")
            with ctx.tool("browser.playtest", build_version=bm["build_version"], runner="playwright/chromium",
                          sandbox=Sandbox().mode) as rec:
                res = Sandbox().run(ws, script, collect=["qa-out"], out_dir=out, timeout=1000)
                rec.result = {"exit_code": res.exit_code, "duration_s": round(res.duration_s, 1),
                              "timed_out": res.timed_out}
            if not res.ok:
                raise RuntimeError(f"QA sandbox failed (exit {res.exit_code}, timeout={res.timed_out}): {res.stdout[-1500:]}")
            qo = out / "qa-out"
            return self._evaluate(ctx, qo, bm, criteria, res.duration_s)

    def _evaluate(self, ctx: AgentContext, qo: Path, bm: dict, criteria: list[dict], duration: float) -> AgentResult:
        bugs: list[BugReportItem] = []
        checks: list[dict] = []

        def bug(check: str, title: str, details: str, owner: str | None = None, severity: str = "blocker",
                evidence: list[str] | None = None, level_index: int | None = None) -> None:
            bugs.append(BugReportItem(id=f"BUG-{ctx.iteration}-{len(bugs) + 1}", check=check, severity=severity,  # type: ignore[arg-type]
                                      owner_agent=owner or CHECK_OWNERS.get(check, "assembly"),  # type: ignore[arg-type]
                                      title=title, details=details[:1500], evidence=evidence or [],
                                      level_index=level_index))

        # ---------------------------------------------------------- static analysis
        tsc_ok = _read(qo / "typecheck.code", "1").strip() == "0"
        tsc_log = _read(qo / "typecheck.log")
        checks.append({"id": "typecheck", "status": "pass" if tsc_ok else "fail",
                       "details": "tsc --noEmit clean" if tsc_ok else tsc_log[-1500:], "kind": "static_analysis"})
        if not tsc_ok:
            from gameforge.agents.assembly import classify_ts_errors

            for b in classify_ts_errors(tsc_log) or [{"owner_agent": "assembly", "title": "Type-check failed",
                                                      "details": tsc_log[-800:], "evidence": []}]:
                bug("typecheck", b["title"], b["details"], b["owner_agent"], evidence=b["evidence"])

        # ---------------------------------------------------------- unit tests
        unit = {"passed": 0, "failed": 0, "total": 0, "failures": []}
        try:
            vj = json.loads(_read(qo / "vitest.json", "{}") or "{}")
            unit.update(passed=vj.get("numPassedTests", 0), failed=vj.get("numFailedTests", 0),
                        total=vj.get("numTotalTests", 0))
            for f in vj.get("testResults", []):
                for a in f.get("assertionResults", []):
                    if a.get("status") == "failed":
                        unit["failures"].append({"file": Path(f.get("name", "")).name, "test": a.get("fullName"),
                                                 "message": ANSI.sub("", " ".join(a.get("failureMessages", [])))[:600]})
        except json.JSONDecodeError:
            unit["failures"].append({"file": "?", "test": "vitest", "message": _read(qo / "vitest.log")[-800:]})
            unit["failed"] = max(1, unit["failed"])
        vitest_ok = _read(qo / "vitest.code", "1").strip() == "0" and unit["failed"] == 0
        checks.append({"id": "unit_tests", "status": "pass" if vitest_ok else "fail", "kind": "unit_test",
                       "details": f"{unit['passed']}/{unit['total']} tests passed"})
        level_failures = [f for f in unit["failures"] if f["file"].startswith("levels")]
        checks.append({"id": "level_validation", "status": "fail" if level_failures else "pass", "kind": "unit_test",
                       "details": f"{len(level_failures)} level(s) failed validation" if level_failures
                       else "all levels structurally valid"})
        if not vitest_ok and not unit["failures"]:
            bug("unit_tests", "Unit test run failed", _read(qo / "vitest.log")[-1500:] or "vitest exited non-zero",
                "assembly")
        for f in unit["failures"]:
            m = re.search(r"level (\d+)", f["test"] or "")
            lvl = int(m.group(1)) - 1 if m else None
            owner = "levels" if f["file"].startswith("levels") else "mechanics" if f["file"].startswith("hooks") else "assembly"
            bug("level_validation" if owner == "levels" else "unit_tests", f"Unit test failed: {f['test']}",
                f["message"], owner, evidence=[f["file"]], level_index=lvl)

        # ---------------------------------------------------------- playtest
        pt_raw = _read(qo / "playtest.json")
        if not pt_raw:
            checks.append({"id": "playtest", "status": "fail", "kind": "automated_playtest",
                           "details": "playtest produced no report: " + _read(qo / "playtest.log")[-1200:]})
            bug("playtest_fatal", "Browser playtest crashed", _read(qo / "playtest.log")[-1500:], "assembly")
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
            elif c["id"] == "all_levels_load":
                for p in c.get("problems", []):
                    bug("all_levels_load", f"Level {p['level_index'] + 1}: {p['problem']}", p["problem"], "levels",
                        level_index=p["level_index"])
            elif c["id"] == "bot_levels":
                for r in c.get("results", []):
                    if not r["cleared"]:
                        bug("bot_levels", f"Bot could not clear level {r['level_index'] + 1}",
                            f"Automated player failed to clear level {r['level_index'] + 1} in {r['shots']} shots",
                            "levels", severity="minor", level_index=r["level_index"])
            elif c["id"] == "no_console_errors":
                hook_errs = c.get("hook_errors", [])
                errs = c.get("errors", [])
                if hook_errs or any("gameforge hooks" in e for e in errs):
                    bug("no_console_errors", "Gameplay hook threw at runtime", "; ".join(hook_errs or errs)[:1500],
                        "mechanics", evidence=["src/generated/hooks.ts"])
                other = [e for e in errs if "gameforge hooks" not in e]
                if other:
                    bug("no_console_errors", "Uncaught errors in browser console", " | ".join(other[:5]), "assembly")
            else:
                bug(c["id"], f"Playtest check failed: {c['id']}", c["details"], severity=severity,
                    level_index=c.get("level_index"))

        # ---------------------------------------------------------- screenshots + reports
        shots = []
        for rel in pt.get("screenshots", []):
            p = qo / rel
            if p.exists():
                a = ctx.publish(f"qa/v{bm['build_version']}/{rel}", p.read_bytes(), type="screenshot",
                                provenance="computed", content_type="image/png", meta={"build_version": bm["build_version"]})
                shots.append({"name": rel, "artifact_id": a.id})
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
            "metrics": {**pt.get("metrics", {}), "sandbox_duration_s": round(duration, 1)},
            "console_errors": pt.get("consoleErrors", [])[:50], "screenshots": shots,
            "playtest_log_tail": _read(qo / "playtest.log")[-4000:],
        }
        ctx.publish("test-report.json", report, type="report", provenance="computed",
                    validation_status="valid" if verdict == "pass" else "invalid")
        br = ctx.publish("bug-report.json", BugReport(iteration=ctx.iteration, bugs=bugs), type="report",
                         provenance="computed")
        s = report["summary"]
        summary = (f"QA {verdict.upper()} on build v{bm['build_version']}: {s['passed']}/{s['checks']} checks passed, "
                   f"{unit['passed']}/{unit['total']} unit tests, {len(blocking)} blocking bug(s)")
        ctx.log(summary, "info" if verdict == "pass" else "warning")
        return AgentResult(summary=summary, verdict=verdict, needs_fix=verdict == "fail",
                           bugs=[b.model_dump() for b in blocking], bug_report_artifact_id=br.id,
                           data={"build_version": bm["build_version"], "qa_summary": s})
