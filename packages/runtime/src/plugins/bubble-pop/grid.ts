/**
 * Hexagonal bubble grid - pure logic, no Phaser dependency (unit tested in node).
 *
 * Convention (shared with the Python level generator):
 *  - even rows have `cols` cells, odd rows have `cols - 1` cells shifted right by one radius
 *  - cell values: -1 empty, 0..5 bubble colour, STONE indestructible stone
 */

export const EMPTY = -1;
export const STONE = 6;
export const MAX_COLORS = 6;

export type Cell = { r: number; c: number };

export function rowLen(r: number, cols: number): number {
  return r % 2 === 0 ? cols : cols - 1;
}

export function neighbors(r: number, c: number, rows: number, cols: number): Cell[] {
  const cand: [number, number][] =
    r % 2 === 0
      ? [[r, c - 1], [r, c + 1], [r - 1, c - 1], [r - 1, c], [r + 1, c - 1], [r + 1, c]]
      : [[r, c - 1], [r, c + 1], [r - 1, c], [r - 1, c + 1], [r + 1, c], [r + 1, c + 1]];
  return cand
    .filter(([rr, cc]) => rr >= 0 && rr < rows && cc >= 0 && cc < rowLen(rr, cols))
    .map(([rr, cc]) => ({ r: rr, c: cc }));
}

export class HexGrid {
  readonly cols: number;
  readonly maxRows: number;
  cells: number[][];

  constructor(cols: number, maxRows: number) {
    this.cols = cols;
    this.maxRows = maxRows;
    this.cells = [];
    for (let r = 0; r < maxRows; r++) this.cells.push(new Array(rowLen(r, cols)).fill(EMPTY));
  }

  static fromStrings(rows: string[], cols: number, maxRows: number): HexGrid {
    const g = new HexGrid(cols, maxRows);
    rows.forEach((row, r) => {
      if (r >= maxRows) return;
      for (let c = 0; c < Math.min(row.length, rowLen(r, cols)); c++) {
        const ch = row[c];
        g.cells[r][c] = ch === "." ? EMPTY : ch === "X" ? STONE : parseInt(ch, 10);
      }
    });
    return g;
  }

  toStrings(): string[] {
    const out = this.cells.map((row) => row.map((v) => (v === EMPTY ? "." : v === STONE ? "X" : String(v))).join(""));
    while (out.length && /^\.*$/.test(out[out.length - 1])) out.pop();
    return out;
  }

  inBounds(r: number, c: number): boolean {
    return r >= 0 && r < this.maxRows && c >= 0 && c < rowLen(r, this.cols);
  }

  get(r: number, c: number): number {
    return this.inBounds(r, c) ? this.cells[r][c] : EMPTY;
  }

  set(r: number, c: number, v: number): void {
    if (this.inBounds(r, c)) this.cells[r][c] = v;
  }

  isEmpty(r: number, c: number): boolean {
    return this.get(r, c) === EMPTY;
  }

  nbs(r: number, c: number): Cell[] {
    return neighbors(r, c, this.maxRows, this.cols);
  }

  occupied(): Cell[] {
    const out: Cell[] = [];
    this.cells.forEach((row, r) => row.forEach((v, c) => v !== EMPTY && out.push({ r, c })));
    return out;
  }

  countColored(): number {
    let n = 0;
    for (const row of this.cells) for (const v of row) if (v >= 0 && v < MAX_COLORS) n++;
    return n;
  }

  colorsPresent(): number[] {
    const s = new Set<number>();
    for (const row of this.cells) for (const v of row) if (v >= 0 && v < MAX_COLORS) s.add(v);
    return [...s].sort((a, b) => a - b);
  }

  lowestOccupiedRow(): number {
    for (let r = this.maxRows - 1; r >= 0; r--) if (this.cells[r].some((v) => v !== EMPTY)) return r;
    return -1;
  }

  /** Same-colour connected cluster containing (r,c). */
  cluster(r: number, c: number, color = this.get(r, c)): Cell[] {
    if (color === EMPTY || color === STONE) return [];
    const seen = new Set<string>();
    const out: Cell[] = [];
    const stack: Cell[] = [{ r, c }];
    while (stack.length) {
      const cur = stack.pop()!;
      const k = `${cur.r},${cur.c}`;
      if (seen.has(k)) continue;
      seen.add(k);
      if (this.get(cur.r, cur.c) !== color) continue;
      out.push(cur);
      for (const n of this.nbs(cur.r, cur.c)) if (!seen.has(`${n.r},${n.c}`)) stack.push(n);
    }
    return out;
  }

  /** Cells not connected to the ceiling (row 0). */
  floating(): Cell[] {
    const anchored = new Set<string>();
    const stack: Cell[] = [];
    for (let c = 0; c < rowLen(0, this.cols); c++) if (!this.isEmpty(0, c)) stack.push({ r: 0, c });
    while (stack.length) {
      const cur = stack.pop()!;
      const k = `${cur.r},${cur.c}`;
      if (anchored.has(k)) continue;
      anchored.add(k);
      for (const n of this.nbs(cur.r, cur.c)) if (!this.isEmpty(n.r, n.c) && !anchored.has(`${n.r},${n.c}`)) stack.push(n);
    }
    return this.occupied().filter((cell) => !anchored.has(`${cell.r},${cell.c}`));
  }

  /** Cells within `radius` hex steps of (r,c) (inclusive of centre). */
  area(r: number, c: number, radius: number): Cell[] {
    const seen = new Map<string, number>([[`${r},${c}`, 0]]);
    const queue: Cell[] = [{ r, c }];
    const out: Cell[] = [{ r, c }];
    while (queue.length) {
      const cur = queue.shift()!;
      const d = seen.get(`${cur.r},${cur.c}`)!;
      if (d >= radius) continue;
      for (const n of this.nbs(cur.r, cur.c)) {
        const k = `${n.r},${n.c}`;
        if (seen.has(k)) continue;
        seen.set(k, d + 1);
        out.push(n);
        queue.push(n);
      }
    }
    return out;
  }

  clone(): HexGrid {
    const g = new HexGrid(this.cols, this.maxRows);
    g.cells = this.cells.map((row) => row.slice());
    return g;
  }
}

/** Geometry mapping grid cells to world coordinates. */
export class GridGeometry {
  constructor(
    public readonly left: number,
    public readonly top: number,
    public readonly radius: number,
    public readonly cols: number,
  ) {}

  get rowHeight(): number {
    return this.radius * Math.sqrt(3);
  }

  get width(): number {
    return this.cols * this.radius * 2;
  }

  get right(): number {
    return this.left + this.width;
  }

  center(r: number, c: number, descent = 0): { x: number; y: number } {
    const x = this.left + this.radius + c * this.radius * 2 + (r % 2 === 1 ? this.radius : 0);
    const y = this.top + this.radius + (r + descent) * this.rowHeight;
    return { x, y };
  }

  /** Approximate cell under a world point. */
  cellAt(x: number, y: number, descent = 0): Cell {
    const r = Math.max(0, Math.round((y - this.top - this.radius) / this.rowHeight - descent));
    const off = r % 2 === 1 ? this.radius : 0;
    const c = Math.round((x - this.left - this.radius - off) / (this.radius * 2));
    return { r, c: Math.max(0, Math.min(rowLen(r, this.cols) - 1, c)) };
  }
}

export type LevelData = {
  index: number;
  name: string;
  cols: number;
  grid: string[];
  colors: number[];
  descent_interval: number;
  shot_limit: number;
  star_thresholds: number[];
};

/** Structural validation mirrored from the Python level generator. Returns a list of errors. */
export function validateLevel(level: LevelData, maxStartRows = 12): string[] {
  const errs: string[] = [];
  if (!level.grid.length) return ["empty grid"];
  if (level.grid.length > maxStartRows) errs.push(`${level.grid.length} rows exceeds ${maxStartRows}`);
  level.grid.forEach((row, r) => {
    if (row.length !== rowLen(r, level.cols)) errs.push(`row ${r} length ${row.length} != ${rowLen(r, level.cols)}`);
    if (!/^[0-5X.]*$/.test(row)) errs.push(`row ${r} has invalid characters`);
  });
  if (errs.length) return errs;
  const g = HexGrid.fromStrings(level.grid, level.cols, Math.max(level.grid.length, 1));
  const used = g.colorsPresent();
  if (!used.length) errs.push("no coloured bubbles");
  if (JSON.stringify(used) !== JSON.stringify([...level.colors].sort((a, b) => a - b)))
    errs.push(`colors ${JSON.stringify(level.colors)} != used ${JSON.stringify(used)}`);
  const floating = g.floating();
  if (floating.length) errs.push(`${floating.length} floating bubble(s) not attached to the ceiling`);
  if (level.descent_interval < 3) errs.push("descent interval < 3");
  if (level.shot_limit && level.shot_limit < Math.ceil(g.countColored() / 2.2)) errs.push("shot limit too low");
  return errs;
}
