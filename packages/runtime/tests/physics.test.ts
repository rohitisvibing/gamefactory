import { describe, expect, it } from "vitest";
import { GridGeometry, HexGrid } from "@runtime/plugins/bubble-pop/grid";
import { planBestShot, resolveShot, traceShot, type PhysicsParams } from "@runtime/plugins/bubble-pop/physics";

const geo = new GridGeometry(30, 118, 30, 11);
const params = (descent = 0): PhysicsParams => ({ geometry: geo, descent, snapTolerance: 0.85, maxRows: 20 });

describe("shot physics", () => {
  it("a straight-up shot into an empty board lands on the ceiling row", () => {
    const g = new HexGrid(11, 20);
    const tr = traceShot(g, params(), 360, 985, -Math.PI / 2);
    expect(tr.landing?.r).toBe(0);
    expect(tr.bounces).toBe(0);
  });

  it("angled shots bounce off walls", () => {
    const g = new HexGrid(11, 20);
    const tr = traceShot(g, params(), 360, 985, (-Math.PI / 2) - 1.2);
    expect(tr.bounces).toBeGreaterThan(0);
    expect(tr.landing).not.toBeNull();
  });

  it("shots collide with existing bubbles and snap to an adjacent empty cell", () => {
    const g = HexGrid.fromStrings(["11111111111", "1111111111", "11111111111"], 11, 20);
    const tr = traceShot(g, params(), 360, 985, -Math.PI / 2);
    expect(tr.landing!.r).toBe(3);
    expect(g.isEmpty(tr.landing!.r, tr.landing!.c)).toBe(true);
  });

  it("matching three pops the cluster and drops unsupported bubbles", () => {
    const g = HexGrid.fromStrings(["22.........", "3........."], 11, 20);
    // place colour 2 next to the two 2s; the 3 hangs only from them
    const res = resolveShot(g, { r: 0, c: 2 }, 2, "normal", 3);
    expect(res.popped.length).toBe(3);
    expect(res.dropped.length).toBe(1); // the 3 hanging below lost support
    expect(g.countColored()).toBe(0);
  });

  it("no pop below the cluster threshold", () => {
    const g = HexGrid.fromStrings(["2.........."], 11, 20);
    const res = resolveShot(g, { r: 0, c: 1 }, 2, "normal", 3);
    expect(res.popped.length).toBe(0);
    expect(g.countColored()).toBe(2);
  });

  it("bomb clears an area including stones", () => {
    const g = HexGrid.fromStrings(["01X01X01X01", "0101010101", "01010101010"], 11, 20);
    const res = resolveShot(g, { r: 1, c: 4 }, -1, "bomb", 3);
    expect(res.popped.length).toBeGreaterThan(8);
  });

  it("lightning clears its row", () => {
    const g = HexGrid.fromStrings(["01234012340", "0123401234"], 11, 20);
    const res = resolveShot(g, { r: 2, c: 0 }, 0, "lightning", 3);
    expect(res.popped.every((c) => c.r === 2)).toBe(true);
  });

  it("the planner finds a popping shot when one exists", () => {
    const g = HexGrid.fromStrings(["11111222221", "1111122222"], 11, 20);
    const plan = planBestShot(g, params(), 360, 985, 2, "normal", 3, 12);
    expect(plan.pops).toBeGreaterThanOrEqual(3);
  });
});
