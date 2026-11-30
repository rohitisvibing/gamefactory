"""Gameplay Engineer agent: writes the game's complete TypeScript source from the design.

There is no pre-built gameplay: the LLM writes every scene, entity, rule, level and screen against Phaser 3 and the
thin @gameforge/kit. Before publishing, the agent verifies its own code in the isolated sandbox - strict type-check,
unit tests, production build and a shortened browser playtest with placeholder art - and repairs failures. QA then
runs the full playtest with the real art plus a visual review against the request.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.agents.workspace import (
    VITE_BUILD,
    apply_changes,
    build_workspace,
    check_killed,
    example_game,
    kit_contract,
    kit_sources,
    read_text,
    topo_order,
    ts_errors,
    validate_files,
)
from gameforge.harness.context import AgentContext
from gameforge.sandbox.executor import Sandbox
from gameforge.schemas.game import CodeChanges, CodePlan, GameCode, GameDesign, GameSpec, SourceFile
from gameforge.tools.llm.base import CACHE_BREAK

MAX_LLM_ROUNDS = 6
MAX_FILES = 14
CHANGES_RULES = (
    "Return a CodeChanges object: prefer small targeted `edits` (each `find` copied exactly from the current file and "
    "unique in it); use `files` only for new files or when most of a file must be rewritten ('' deletes a file). Keep "
    "every unchanged part as is.")
# Self-test failures that placeholder art / a software renderer can cause are not the code's fault.
IGNORED_SELF_TEST = {"assets_loaded", "performance", "network"}

SELF_TEST_SCRIPT = (
    "mkdir -p .gf; set +e; "
    "node_modules/.bin/tsc --noEmit -p . > .gf/tsc.log 2>&1; echo $? > .gf/tsc.code; "
    "if [ \"$(cat .gf/tsc.code)\" = \"0\" ]; then "
    "  node_modules/.bin/vitest run --passWithNoTests > .gf/vitest.log 2>&1; echo $? > .gf/vitest.code; "
    "  " + VITE_BUILD + "; "
    "  if [ \"$(cat .gf/build.code)\" = \"0\" ]; then node .qa/playtest.mjs dist .gf/qa > .gf/playtest.log 2>&1; fi; "
    "fi; exit 0"
)

PHASER_NOTES = """\
Phaser 3.90 typing notes (strict mode):
- Arcade overlap/collider callbacks receive `Phaser.Types.Physics.Arcade.GameObjectWithBody | Phaser.Physics.Arcade.Body |
  Phaser.Physics.Arcade.StaticBody | Phaser.Tilemaps.Tile`; cast inside: `(a, b) => this.hit(b as Phaser.Physics.Arcade.Sprite)`.
- `group.create(x, y, key)` returns `any`: cast it, e.g. `as Phaser.Physics.Arcade.Sprite`.
- Arcade bodies: `sprite.body as Phaser.Physics.Arcade.Body`; `body.blocked.down` / `body.touching.down` for ground checks.
- `this.input.keyboard!` is possibly null in types: use the non-null assertion or a guard.
- Static groups: `this.physics.add.staticGroup()`; after resizing a static sprite call `refreshBody()`.
- Timers: `this.time.addEvent({ delay, loop: true, callback })`; remove them on shutdown.
- Text: `this.add.text(x, y, str, { fontFamily, fontSize: "24px", color: "#fff" })`.
- Tweens: `this.tweens.add({ targets, alpha: 0, duration: 300, onComplete: () => ... })`.
- Particles (3.60+ API): `this.add.particles(x, y, textureKey, { speed: {min: 50, max: 200}, lifespan: 500, quantity: 10,
  emitting: false })` then `emitter.explode(16)`.
- Generated textures: `const g = this.make.graphics({x:0, y:0}, false); g.fillStyle(0xffffff).fillCircle(8,8,8);
  g.generateTexture("spark", 16, 16); g.destroy();`
- Camera follow: `this.cameras.main.startFollow(player, true, 0.1, 0.1); this.cameras.main.setBounds(0, 0, worldW, worldH);
  this.physics.world.setBounds(0, 0, worldW, worldH);` HUD elements need `.setScrollFactor(0)` (kit.label/button already do).
"""


class GameplayAgent(BaseAgent):
    id = "gameplay"
    name = "Gameplay Engineer"
    description = "Writes the game's complete source code and verifies it in the sandbox"
    inputs = ["game-spec.json", "game-design.json", "architecture.md"]
    outputs = ["game-code.json", "game-src/*"]

    # ------------------------------------------------------------------ prompt
    def _context(self, spec: GameSpec, design: GameDesign, arch: str) -> str:
        kit = "\n\n".join(f"### src/kit/{name}\n```ts\n{src}\n```" for name, src in kit_sources().items())
        example = "\n\n".join(f"### {path}\n```ts\n{src}\n```" for path, src in example_game().items())
        assets = "\n".join(f"- `{a.key}` ({a.kind}, native {a.width}x{a.height}, transparent={a.transparent}): "
                           f"{a.description}" for a in design.assets)
        return (
            f"# Contract\n{kit_contract()}\n\n# @gameforge/kit source (read-only, already in the project)\n{kit}\n\n"
            f"# Example game (shows correct kit usage only - your game is a different, much richer game)\n{example}\n\n"
            f"# {PHASER_NOTES}\n"
            f"# Game specification\n```json\n{spec.model_dump_json(indent=2)}\n```\n\n"
            f"# Architecture\n{arch}\n\n"
            f"# Game design\n```json\n{design.model_dump_json(indent=2)}\n```\n\n"
            f"# Generated art (texture keys)\n{assets}\n"
        )

    @staticmethod
    def _files_block(files: dict[str, str]) -> str:
        return "\n\n".join(f"### {p}\n```ts\n{c}\n```" for p, c in sorted(files.items()))

    # ------------------------------------------------------------------ verification
    def _self_test(self, ctx: AgentContext, spec: GameSpec, design: GameDesign, files: dict[str, str],
                   round_no: int) -> tuple[bool, str, dict]:
        """Type-check, unit-test, build and playtest in the sandbox. Returns (ok, problems_text, summary)."""
        problems = validate_files(files)
        if problems:
            return False, "Policy violations:\n- " + "\n- ".join(problems), {"stage": "policy"}
        assets = [{"key": a.key, "file": f"{a.key}.png", "kind": a.kind, "width": a.width, "height": a.height,
                   "transparent": a.transparent, "description": a.description} for a in design.assets]
        with tempfile.TemporaryDirectory(prefix="gf-gameplay-") as tmp:
            ws = Path(tmp) / "ws"
            build_workspace(ws, title=spec.title, files=files, assets=assets, include_qa=True)
            out = Path(tmp) / "out"
            ctx.progress(f"Self-test round {round_no}: type-check, unit tests, build and playtest in the sandbox")
            with ctx.tool("code_executor.run", command="tsc + vitest + vite build + playtest", round=round_no,
                          sandbox=Sandbox().mode) as rec:
                res = Sandbox().run(ws, SELF_TEST_SCRIPT, collect=[".gf"], out_dir=out, timeout=900,
                                    env={"QA_SOAK_MS": "12000"})
                rec.result = {"exit_code": res.exit_code, "duration_s": round(res.duration_s, 1),
                              "timed_out": res.timed_out}
            if not res.ok:
                raise RuntimeError(f"sandbox failed (exit {res.exit_code}, timeout={res.timed_out}): {res.stdout[-1500:]}")
            g = out / ".gf"
            for step in ("tsc", "vitest", "build"):
                check_killed(read_text(g / f"{step}.code"), step)
            if read_text(g / "tsc.code", "1").strip() != "0":
                errs = ts_errors(read_text(g / "tsc.log"))
                return False, ("TypeScript errors (tsc --noEmit, strict):\n" + "\n".join(errs or [read_text(g / "tsc.log")[-3000:]])), \
                    {"stage": "typecheck", "errors": len(errs)}
            if read_text(g / "vitest.code", "0").strip() != "0":
                return False, "Unit tests failed:\n" + read_text(g / "vitest.log")[-4000:], {"stage": "unit_tests"}
            if read_text(g / "build.code", "1").strip() != "0":
                return False, "vite build failed:\n" + read_text(g / "build.log")[-3000:], {"stage": "build"}
            raw = read_text(g / "qa" / "playtest.json")
            if not raw:
                return False, "Browser playtest crashed:\n" + read_text(g / "playtest.log")[-3000:], {"stage": "playtest"}
            pt = json.loads(raw)
            failed = [c for c in pt["checks"] if c["status"] == "fail" and c["id"] not in IGNORED_SELF_TEST]
            summary = {"stage": "playtest", "passed": sum(c["status"] == "pass" for c in pt["checks"]),
                       "checks": len(pt["checks"]), "failed": [c["id"] for c in failed]}
            if failed:
                lines = [f"- {c['id']}: {c['details']}" for c in failed]
                errs = pt.get("consoleErrors", [])[:8]
                return False, ("Browser playtest failures (QA plays the game with the declared controls):\n"
                               + "\n".join(lines)
                               + (("\nConsole errors:\n" + "\n".join(errs)) if errs else "")), summary
            return True, "", summary

    # ------------------------------------------------------------------ generation
    def _write_game(self, ctx: AgentContext, system: str, context: str) -> tuple[dict[str, str], list[str]]:
        """Plan the files, then write them one call per file in dependency order (bounded output per call).

        The plan and every finished file are checkpointed as artifacts, so a retried task resumes where it stopped.
        """
        prior = ctx.optional_json("code-plan.json")
        if prior and prior.get("iteration") == ctx.iteration:
            plan = CodePlan.model_validate({k: prior[k] for k in ("overview", "files")})
            ctx.log("resuming from the checkpointed code plan")
        else:
            ctx.progress("Planning the source files")
            plan = ctx.llm_structured(
                system,
                f"{context}{CACHE_BREAK}# Task\nPlan the source files for this game (at most {MAX_FILES}, each under "
                "~450 lines). Include src/game/index.ts (exports `game`), an import-free config/data module, and one "
                "module per scene / major system / entity type as appropriate. For every file give its purpose, the "
                "planned files it imports and the exact exported names and TypeScript signatures that other files "
                "will rely on.",
                CodePlan, effort="medium", max_tokens=16000)
            ctx.publish("code-plan.json", {**plan.model_dump(), "iteration": ctx.iteration}, type="design")
        items = topo_order([f.model_dump() for f in plan.files][:MAX_FILES])
        if not any(i["path"] == "src/game/index.ts" for i in items):
            items.append({"path": "src/game/index.ts", "purpose": "exports `game: GameDefinition`", "depends_on": [],
                          "exports": "export const game: GameDefinition"})
        plan_txt = plan.overview + "\n" + "\n".join(
            f"- {i['path']}: {i['purpose']}\n  imports: {', '.join(i['depends_on']) or '-'}\n  exports: {i['exports']}"
            for i in items)
        files: dict[str, str] = {}
        for n, item in enumerate(items, 1):
            ctx.check_cancelled()
            path = item["path"]
            try:
                files[path] = ctx.input_bytes(f"game-draft/{ctx.iteration}/{path}").decode()
                continue  # checkpointed by an earlier attempt
            except Exception:  # noqa: BLE001 - no checkpoint yet
                pass
            ctx.progress(f"Writing {path} ({n}/{len(items)})")
            deps = [d for d in item.get("depends_on", []) if d in files]
            dep_txt = "\n\n".join(f"### {d}\n```ts\n{files[d]}\n```" for d in deps) or "(none)"
            f = ctx.llm_structured(
                system,
                f"{context}\n# File plan\n{plan_txt}{CACHE_BREAK}# Files it imports (already written)\n{dep_txt}\n\n"
                f"# Task\nWrite the complete contents of `{path}` ({item['purpose']}). It must match the plan's exports "
                "exactly, use other files only through their planned exports, import only from planned files, the kit, "
                "phaser (or vitest for tests), and be complete (no TODOs, placeholders or elided code). Return path and "
                "content.",
                SourceFile, effort="medium", max_tokens=32000)
            files[path] = f.content
            ctx.publish(f"game-draft/{ctx.iteration}/{path}", f.content, type="code",
                        content_type="text/plain; charset=utf-8", validation_status="unvalidated")
        return files, [plan.overview[:500]]

    def _changes(self, ctx: AgentContext, system: str, prompt: str, effort: str,
                 images: list[tuple[str, bytes]] | None = None) -> CodeChanges:
        return ctx.llm_structured(system, prompt + "\n\n" + CHANGES_RULES, CodeChanges, effort=effort,
                                  max_tokens=32000, images=images or None)

    # ------------------------------------------------------------------ main
    def run(self, ctx: AgentContext) -> AgentResult:
        self.require_llm(ctx)
        # Writing a whole game is the most expensive task: it may use up to the full project budget.
        ctx.budgets["max_cost_usd_per_task"] = max(ctx.budgets["max_cost_usd_per_task"],
                                                   ctx.budgets["max_cost_usd_per_project"])
        ctx.budgets["max_llm_calls_per_task"] = max(ctx.budgets["max_llm_calls_per_task"], MAX_FILES + MAX_LLM_ROUNDS + 4)
        # Each call re-reads the (cached) design context, so token volume is high while cost stays bounded.
        ctx.budgets["max_tokens_per_task"] = max(ctx.budgets["max_tokens_per_task"], 6_000_000)
        spec = ctx.input_json("game-spec.json", GameSpec)
        design = ctx.input_json("game-design.json", GameDesign)
        arch = ctx.input_bytes("architecture.md").decode()
        system = (self.SYSTEM_PREAMBLE + " You are a senior TypeScript / Phaser 3 game engineer who ships complete, "
                  "polished, bug-free games. You write all of the game's code yourself.")
        context = self._context(spec, design, arch)

        files: dict[str, str]
        edit_problems: list[str] = []
        if ctx.kind == "fix" and (prev := ctx.optional_json("game-code.json")):
            files = {f["path"]: f["content"] for f in prev["files"]}
            saved = ctx.optional_json(f"game-draft/{ctx.iteration}/fix.json")
            images = self._qa_screenshots(ctx)
            ctx.progress(f"Fixing {len(ctx.task_input.get('bugs', []))} QA issue(s)")
            ch = CodeChanges.model_validate(saved) if saved else self._changes(
                ctx, system,
                f"{context}{CACHE_BREAK}# Current source\n{self._files_block(files)}\n\n# QA findings\n{self.bugs_text(ctx)}\n"
                + ("The attached screenshots are from QA's playtest of the current build.\n" if images else "")
                + "Fix every finding at its root cause and keep everything else working.",
                "high", images)
            files, edit_problems = apply_changes(files, [e.model_dump() for e in ch.edits],
                                                 [f.model_dump() for f in ch.files])
            notes = [ch.summary]
            if not saved:  # checkpoint: a retry must not pay for this repair again
                ctx.publish(f"game-draft/{ctx.iteration}/fix.json", ch, type="code", validation_status="unvalidated")
        else:
            files, notes = self._write_game(ctx, system, context)

        rounds: list[dict] = []
        ok = False
        for round_no in range(1, MAX_LLM_ROUNDS + 1):
            ok, problems, summary = self._self_test(ctx, spec, design, files, round_no)
            if edit_problems:
                problems = ("Some of your previous edits could not be applied:\n- " + "\n- ".join(edit_problems)
                            + "\n\n" + problems)
            rounds.append({"round": round_no, "ok": ok, **summary})
            if ok:
                ctx.log(f"self-test passed in round {round_no}: {summary}")
                break
            ctx.log(f"self-test round {round_no} failed ({summary.get('stage')}); repairing", "warning")
            if round_no == MAX_LLM_ROUNDS:
                break
            ch = self._changes(
                ctx, system,
                f"{context}{CACHE_BREAK}# Current source\n{self._files_block(files)}\n\n# Problems found by the sandbox\n"
                f"{problems[:12000]}\n\nFix all of these at their root cause (do not weaken the game or the QA bridge "
                "to pass).",
                "medium" if summary.get("stage") in ("typecheck", "policy") else "high")
            files, edit_problems = apply_changes(files, [e.model_dump() for e in ch.edits],
                                                 [f.model_dump() for f in ch.files])
            notes.append(ch.summary)
        if not ok:
            raise RuntimeError(f"game code still failing its sandbox self-test after {MAX_LLM_ROUNDS} rounds: "
                               f"{rounds[-1]}")

        inject = ctx.project["options"].get("inject_defect")
        if inject in ("code_type_error", "runtime_error") and ctx.kind != "fix":
            files = dict(files)
            files["src/game/index.ts"] += ("\n// QA self-test: deliberate defect (options.inject_defect)\n"
                                           + ('export const __gfDefect: number = "not a number";\n'
                                              if inject == "code_type_error" else
                                              'setTimeout(() => { throw new Error("GameForge injected runtime defect"); }, 4000);\n'))
            ctx.log(f"QA self-test: shipping a deliberate defect ({inject})", "warning")

        code = GameCode(summary=" | ".join(notes)[:4000], files=[SourceFile(path=p, content=c)
                                                                 for p, c in sorted(files.items())])
        ctx.publish("game-code.json", code, type="code",
                    meta={"files": len(files), "lines": sum(c.count("\n") + 1 for c in files.values()),
                          "self_test": rounds, "injected_defect": inject if inject != "none" else None})
        for p, c in files.items():
            ctx.publish(f"game-src/{p}", c, type="code", content_type="text/plain; charset=utf-8")
        lines = sum(c.count("\n") + 1 for c in files.values())
        return AgentResult(summary=f"{len(files)} files, {lines} lines of TypeScript; sandbox self-test passed in "
                                   f"round {len(rounds)} ({rounds[-1].get('passed')}/{rounds[-1].get('checks')} playtest checks)",
                           data={"files": len(files), "lines": lines, "rounds": len(rounds)})

    @staticmethod
    def _qa_screenshots(ctx: AgentContext) -> list[tuple[str, bytes]]:
        """Screenshots from the QA run that produced these bugs (for visual findings)."""
        if not any(b.get("check") == "design_conformance" for b in ctx.task_input.get("bugs", [])):
            return []
        report = ctx.optional_json("test-report.json")
        if not report:
            return []
        out: list[tuple[str, bytes]] = []
        bv = report.get("build_version")
        for s in report.get("screenshots", [])[:6]:
            try:
                out.append(("image/png", ctx.input_bytes(f"qa/v{bv}/{s['name']}")))
            except Exception:  # noqa: BLE001 - screenshots are optional context
                continue
        return out
