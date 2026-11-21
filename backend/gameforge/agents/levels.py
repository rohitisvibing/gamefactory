"""Level Generation agent: concrete hex-grid levels + validation report.

Grid convention (identical to packages/runtime/src/plugins/bubble-pop/grid.ts):
  * even rows have `cols` cells, odd rows have `cols - 1` cells shifted right by one radius
  * characters: '0'-'5' bubble colour (palette index), 'X' indestructible stone, '.' empty
"""

from __future__ import annotations

import math
import random

from gameforge.agents.base import AgentResult, BaseAgent
from gameforge.harness.context import AgentContext
from gameforge.schemas.game import GameDesign, Level, LevelDesign, LevelOutline, LevelSet

COLS = 11
MAX_START_ROWS = 12
DANGER_ROW = 13


def row_len(r: int, cols: int = COLS) -> int:
    return cols if r % 2 == 0 else cols - 1


def neighbors(r: int, c: int, nrows: int, cols: int = COLS) -> list[tuple[int, int]]:
    if r % 2 == 0:
        cand = [(r, c - 1), (r, c + 1), (r - 1, c - 1), (r - 1, c), (r + 1, c - 1), (r + 1, c)]
    else:
        cand = [(r, c - 1), (r, c + 1), (r - 1, c), (r - 1, c + 1), (r + 1, c), (r + 1, c + 1)]
    return [(rr, cc) for rr, cc in cand if 0 <= rr < nrows and 0 <= cc < row_len(rr, cols)]


def connected_to_top(grid: list[str], cols: int = COLS) -> set[tuple[int, int]]:
    n = len(grid)
    seen: set[tuple[int, int]] = set()
    stack = [(0, c) for c in range(len(grid[0])) if grid[0][c] != "."] if n else []
    while stack:
        cell = stack.pop()
        if cell in seen:
            continue
        seen.add(cell)
        for nb in neighbors(*cell, n, cols):
            if nb not in seen and grid[nb[0]][nb[1]] != ".":
                stack.append(nb)
    return seen


def _depths(pattern: str, rows: int, cols: int, rnd: random.Random) -> list[int]:
    """Per-column hanging depth (number of rows) - guarantees ceiling connectivity."""
    center = (cols - 1) / 2
    out = []
    for c in range(cols):
        d = abs(c - center) / max(center, 1)
        if pattern in ("rows", "checker", "random"):
            v = rows
        elif pattern == "pyramid":
            v = rows * (1 - 0.6 * d)
        elif pattern == "diamond":
            v = rows * (1 - 0.75 * d) + 1
        elif pattern == "waves":
            v = rows * (0.65 + 0.35 * math.sin(c * 0.9))
        elif pattern == "columns":
            v = rows if c % 3 != 1 else rows * 0.45
        elif pattern == "zigzag":
            v = rows * (0.55 + 0.45 * ((c % 4) / 3))
        elif pattern == "ring":
            v = rows * (0.6 + 0.4 * d)
        elif pattern == "heart":
            v = rows * (0.75 + 0.25 * math.cos(abs(c - center) * 0.9)) - (rows * 0.35 if d < 0.12 else 0)
        else:
            v = rows
        out.append(max(1, min(rows, round(v))))
    return out


def generate_level(outline: LevelOutline, palette_size: int = 6, seed: int = 0) -> Level:
    rnd = random.Random(seed * 7919 + outline.index * 104729 + 17)
    rows = min(outline.rows, MAX_START_ROWS)
    ncolors = max(2, min(outline.colors, palette_size))
    color_ids = rnd.sample(range(palette_size), ncolors)
    depths = _depths(outline.pattern, rows, COLS, rnd)
    cells: list[list[str]] = []
    for r in range(rows):
        row = []
        for c in range(row_len(r)):
            depth = depths[min(c, COLS - 1)] if r % 2 == 0 else min(depths[c], depths[min(c + 1, COLS - 1)])
            row.append("?" if r < depth else ".")
        cells.append(row)
    # colour assignment with small same-colour clusters for satisfying pops
    for r in range(rows):
        for c in range(len(cells[r])):
            if cells[r][c] != "?":
                continue
            if outline.pattern == "checker":
                col = color_ids[((r // 2) + (c // 2)) % ncolors]
            else:
                nbs = [cells[a][b] for a, b in neighbors(r, c, rows) if cells[a][b] not in ("?", ".", "X")]
                col = int(rnd.choice(nbs)) if nbs and rnd.random() < 0.45 else rnd.choice(color_ids)
            cells[r][c] = str(col)
    # stones (never in the top row so every colour cluster stays reachable)
    filled = [(r, c) for r in range(1, rows) for c in range(len(cells[r])) if cells[r][c] != "."]
    for r, c in rnd.sample(filled, int(len(filled) * outline.stone_ratio)):
        cells[r][c] = "X"
    grid = ["".join(row) for row in cells]
    # drop anything not hanging from the ceiling
    keep = connected_to_top(grid)
    grid = ["".join(ch if (r, c) in keep else "." for c, ch in enumerate(row)) for r, row in enumerate(grid)]
    # ensure every chosen colour is present
    present = sorted({int(ch) for row in grid for ch in row if ch.isdigit()})
    colored = sum(ch.isdigit() for row in grid for ch in row)
    thresholds = [colored * 10, colored * 18, colored * 28]
    return Level(index=outline.index, name=outline.name, cols=COLS, grid=grid, colors=present,
                 descent_interval=outline.descent_interval, shot_limit=outline.shot_limit,
                 star_thresholds=thresholds)


def validate_level(level: Level) -> list[str]:
    errs: list[str] = []
    if not level.grid:
        return ["empty grid"]
    if len(level.grid) > MAX_START_ROWS:
        errs.append(f"{len(level.grid)} rows exceeds max {MAX_START_ROWS} (danger row {DANGER_ROW})")
    for r, row in enumerate(level.grid):
        if len(row) != row_len(r, level.cols):
            errs.append(f"row {r} has length {len(row)}, expected {row_len(r, level.cols)}")
        bad = set(row) - set("012345X.")
        if bad:
            errs.append(f"row {r} has invalid characters {sorted(bad)}")
    if errs:
        return errs
    used = {int(ch) for row in level.grid for ch in row if ch.isdigit()}
    if not used:
        errs.append("level has no coloured bubbles")
    if used != set(level.colors):
        errs.append(f"colors list {level.colors} does not match colours used {sorted(used)}")
    keep = connected_to_top(level.grid, level.cols)
    floating = [(r, c) for r, row in enumerate(level.grid) for c, ch in enumerate(row) if ch != "." and (r, c) not in keep]
    if floating:
        errs.append(f"{len(floating)} floating bubble(s) not connected to the ceiling, e.g. {floating[:3]}")
    if level.descent_interval < 3:
        errs.append("descent interval below 3 shots is unfair")
    colored = sum(ch.isdigit() for row in level.grid for ch in row)
    if level.shot_limit and level.shot_limit < math.ceil(colored / 2.2):
        errs.append(f"shot limit {level.shot_limit} too low for {colored} bubbles (unwinnable)")
    return errs


class LevelsAgent(BaseAgent):
    id = "levels"
    name = "Level Generator"
    description = "Generates concrete level grids and validates them"
    inputs = ["level-design.json", "game-design.json"]
    outputs = ["levels.json", "level-validation-report.json"]
    uses_llm = False  # procedural generation from the (LLM or deterministic) level design

    def run(self, ctx: AgentContext) -> AgentResult:
        design = ctx.input_json("level-design.json", LevelDesign)
        game_design = ctx.input_json("game-design.json", GameDesign)
        outlines = list(design.outlines)
        seed = ctx.iteration
        # Fix mode: soften levels QA could not clear, regenerate any flagged as invalid.
        flagged = {b.get("level_index") for b in ctx.task_input.get("bugs", []) if b.get("level_index") is not None}
        if ctx.kind == "fix":
            ctx.log(f"fix mode: {len(ctx.task_input.get('bugs', []))} bug(s); flagged levels {sorted(flagged)}")
            for i, o in enumerate(outlines):
                if o.index in flagged and any("clear" in (b.get("title", "") + b.get("check", "")).lower()
                                              for b in ctx.task_input.get("bugs", []) if b.get("level_index") == o.index):
                    outlines[i] = o.model_copy(update={"rows": max(2, o.rows - 1), "colors": max(2, o.colors - 1),
                                                       "descent_interval": min(30, o.descent_interval + 3)})
        levels: list[Level] = []
        report = []
        for o in outlines:
            lvl = None
            errs: list[str] = []
            for attempt in range(6):  # self-repair: regenerate with new seeds until valid
                lvl = generate_level(o, seed=seed * 31 + attempt)
                errs = validate_level(lvl)
                if not errs:
                    break
            assert lvl is not None
            levels.append(lvl)
            report.append({"index": o.index, "name": o.name, "valid": not errs, "errors": errs,
                           "bubbles": sum(ch.isdigit() for row in lvl.grid for ch in row),
                           "stones": sum(ch == "X" for row in lvl.grid for ch in row),
                           "rows": len(lvl.grid), "colors": lvl.colors})
        injected = None
        if ctx.project["options"].get("inject_defect") == "level_floating" and ctx.kind != "fix" and len(levels) > 1:
            # QA self-test: deliberately ship a floating island so the QA loop must catch and route it back.
            lv = levels[1]
            grid = list(lv.grid)
            while len(grid) < 6:
                grid.append("." * row_len(len(grid)))
            grid[4] = "." * row_len(4)  # cut the board...
            mid = row_len(5) // 2
            grid[5] = "." * mid + str(lv.colors[0]) + "." * (row_len(5) - mid - 1)  # ...and leave an island
            levels[1] = lv.model_copy(update={"grid": grid})
            injected = "level_floating"
            ctx.log("QA self-test: injected a floating bubble into level 2 (options.inject_defect)", "warning")
        level_set = LevelSet(template="bubble_pop", levels=levels)
        valid = all(r["valid"] for r in report)
        ctx.publish("levels.json", level_set, type="config", provenance="computed",
                    validation_status="valid" if valid else "invalid",
                    meta={"injected_defect": injected} if injected else {})
        ctx.publish("level-validation-report.json",
                    {"valid": valid, "levels": report, "power_up_unlocks": {p.id: p.unlock_level for p in game_design.power_ups},
                     "injected_defect": injected},
                    type="report", provenance="computed")
        if not valid:
            from gameforge.harness.context import NonRetryableError

            raise NonRetryableError(f"could not produce valid levels: {[r for r in report if not r['valid']][:3]}")
        return AgentResult(summary=f"{len(levels)} levels generated and validated "
                                   f"({sum(r['bubbles'] for r in report)} bubbles total)"
                                   + (" + injected QA self-test defect" if injected else ""))
