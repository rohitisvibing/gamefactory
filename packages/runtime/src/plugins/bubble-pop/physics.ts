/**
 * Shot physics and resolution - pure logic shared by the game, the aim guide and the QA bot.
 */
import { EMPTY, GridGeometry, HexGrid, STONE, type Cell } from "./grid";

export type ShotKind = "normal" | "bomb" | "rainbow" | "lightning" | "fireball";

export type TraceResult = {
  /** Cell the projectile snaps into (null for fireballs or if no valid cell). */
  landing: Cell | null;
  /** Path points (world coords) including wall bounces. */
  path: { x: number; y: number }[];
  /** Cells burned through by a fireball. */
  burned: Cell[];
  bounces: number;
};

export type PhysicsParams = {
  geometry: GridGeometry;
  descent: number;
  snapTolerance: number;
  maxRows: number;
};

/** Simulate a projectile launched from (x0,y0) at angle (radians, measured from +x axis, upward is negative y). */
export function traceShot(
  grid: HexGrid,
  p: PhysicsParams,
  x0: number,
  y0: number,
  angle: number,
  kind: ShotKind = "normal",
  maxBounces = 12,
): TraceResult {
  const g = p.geometry;
  const R = g.radius;
  let x = x0;
  let y = y0;
  let dx = Math.cos(angle);
  let dy = Math.sin(angle);
  const step = R / 4;
  const path = [{ x, y }];
  const burned: Cell[] = [];
  const burnedKeys = new Set<string>();
  let bounces = 0;
  const ceilingY = g.top + R + p.descent * g.rowHeight;
  const collideDist = 2 * R * p.snapTolerance;
  for (let i = 0; i < 6000; i++) {
    x += dx * step;
    y += dy * step;
    if (x < g.left + R) {
      x = g.left + R + (g.left + R - x);
      dx = -dx;
      bounces++;
      path.push({ x, y });
    } else if (x > g.right - R) {
      x = g.right - R - (x - (g.right - R));
      dx = -dx;
      bounces++;
      path.push({ x, y });
    }
    if (bounces > maxBounces || y > y0 + 10) break;
    if (y <= ceilingY) {
      path.push({ x, y: ceilingY });
      if (kind === "fireball") return { landing: null, path, burned, bounces };
      return { landing: snapCell(grid, p, x, ceilingY, null), path, burned, bounces };
    }
    // collision with occupied cells near the projectile
    const approx = g.cellAt(x, y, p.descent);
    for (let rr = approx.r - 2; rr <= approx.r + 2; rr++) {
      for (let cc = approx.c - 2; cc <= approx.c + 2; cc++) {
        if (!grid.inBounds(rr, cc) || grid.isEmpty(rr, cc)) continue;
        const k = `${rr},${cc}`;
        if (burnedKeys.has(k)) continue;
        const ctr = g.center(rr, cc, p.descent);
        if (Math.hypot(ctr.x - x, ctr.y - y) < collideDist) {
          if (kind === "fireball") {
            burnedKeys.add(k);
            burned.push({ r: rr, c: cc });
            continue;
          }
          path.push({ x, y });
          return { landing: snapCell(grid, p, x, y, { r: rr, c: cc }), path, burned, bounces };
        }
      }
    }
  }
  path.push({ x, y });
  return { landing: null, path, burned, bounces };
}

/** Choose the empty cell nearest to (x,y), preferring neighbours of the cell that was hit. */
export function snapCell(grid: HexGrid, p: PhysicsParams, x: number, y: number, hit: Cell | null): Cell | null {
  const g = p.geometry;
  const candidates: Cell[] = [];
  const approx = g.cellAt(x, y, p.descent);
  candidates.push(approx);
  for (const n of grid.nbs(approx.r, approx.c)) candidates.push(n);
  if (hit) for (const n of grid.nbs(hit.r, hit.c)) candidates.push(n);
  let best: Cell | null = null;
  let bestD = Infinity;
  for (const cand of candidates) {
    if (!grid.inBounds(cand.r, cand.c) || !grid.isEmpty(cand.r, cand.c) || cand.r >= p.maxRows) continue;
    // must be attached: row 0 or touching an occupied cell
    const attached = cand.r === 0 || grid.nbs(cand.r, cand.c).some((n) => !grid.isEmpty(n.r, n.c));
    if (!attached) continue;
    const ctr = g.center(cand.r, cand.c, p.descent);
    const d = Math.hypot(ctr.x - x, ctr.y - y);
    if (d < bestD) {
      bestD = d;
      best = cand;
    }
  }
  return best;
}

export type Resolution = {
  placed: Cell | null;
  popped: Cell[];
  dropped: Cell[];
  color: number;
};

/**
 * Apply a landed shot to the grid (mutates `grid`). Returns popped and dropped cells.
 * Power-ups: bomb clears radius 2 (incl. stones), lightning clears the landing row,
 * rainbow adopts the colour of its largest neighbouring cluster, fireball removes burned cells.
 */
export function resolveShot(
  grid: HexGrid,
  landing: Cell | null,
  color: number,
  kind: ShotKind,
  minCluster: number,
  burned: Cell[] = [],
): Resolution {
  let popped: Cell[] = [];
  let finalColor = color;
  if (kind === "fireball") {
    popped = burned.filter((c) => !grid.isEmpty(c.r, c.c));
    for (const c of popped) grid.set(c.r, c.c, EMPTY);
    const dropped = grid.floating();
    for (const c of dropped) grid.set(c.r, c.c, EMPTY);
    return { placed: null, popped, dropped, color };
  }
  if (!landing) return { placed: null, popped: [], dropped: [], color };
  if (kind === "rainbow") {
    let bestColor = -1;
    let bestSize = 0;
    for (const n of grid.nbs(landing.r, landing.c)) {
      const v = grid.get(n.r, n.c);
      if (v < 0 || v === STONE) continue;
      const size = grid.cluster(n.r, n.c).length;
      if (size > bestSize) {
        bestSize = size;
        bestColor = v;
      }
    }
    finalColor = bestColor >= 0 ? bestColor : color;
  }
  if (kind === "bomb") {
    popped = grid.area(landing.r, landing.c, 2).filter((c) => !grid.isEmpty(c.r, c.c));
    for (const c of popped) grid.set(c.r, c.c, EMPTY);
  } else if (kind === "lightning") {
    grid.set(landing.r, landing.c, finalColor);
    popped = grid.cells[landing.r].map((_, c) => ({ r: landing.r, c })).filter((c) => !grid.isEmpty(c.r, c.c));
    for (const c of popped) grid.set(c.r, c.c, EMPTY);
  } else {
    grid.set(landing.r, landing.c, finalColor);
    const cl = grid.cluster(landing.r, landing.c);
    const threshold = kind === "rainbow" ? Math.max(2, minCluster - 1) : minCluster;
    if (cl.length >= threshold) {
      popped = cl;
      for (const c of cl) grid.set(c.r, c.c, EMPTY);
    }
  }
  let dropped: Cell[] = [];
  if (popped.length) {
    dropped = grid.floating();
    for (const c of dropped) grid.set(c.r, c.c, EMPTY);
  }
  return { placed: kind === "normal" || kind === "rainbow" ? landing : null, popped, dropped, color: finalColor };
}

export type PlannedShot = { angle: number; pops: number; drops: number; score: number };

/** Greedy shot planner used by the QA bot and the optional aim assist. */
export function planBestShot(
  grid: HexGrid,
  p: PhysicsParams,
  x0: number,
  y0: number,
  color: number,
  kind: ShotKind,
  minCluster: number,
  minAngleDeg: number,
): PlannedShot {
  const minA = (minAngleDeg * Math.PI) / 180;
  let best: PlannedShot = { angle: -Math.PI / 2, pops: -1, drops: 0, score: -Infinity };
  const steps = 160;
  for (let i = 0; i <= steps; i++) {
    const angle = -Math.PI + minA + ((Math.PI - 2 * minA) * i) / steps;
    const tr = traceShot(grid, p, x0, y0, angle, kind);
    if (!tr.landing && kind !== "fireball") continue;
    const sim = grid.clone();
    const res = resolveShot(sim, tr.landing, color, kind, minCluster, tr.burned);
    let score = res.popped.length * 10 + res.dropped.length * 14;
    if (!res.popped.length && tr.landing) {
      // no pop: prefer touching same colour, avoid going low, prefer fewer bounces
      const same = sim.nbs(tr.landing.r, tr.landing.c).filter((n) => sim.get(n.r, n.c) === color).length;
      score = same * 3 - tr.landing.r * 0.6 - tr.bounces * 0.2;
    }
    if (score > best.score) best = { angle, pops: res.popped.length, drops: res.dropped.length, score };
  }
  return best;
}
