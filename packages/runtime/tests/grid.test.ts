import { describe, expect, it } from "vitest";
import { EMPTY, GridGeometry, HexGrid, STONE, neighbors, rowLen, validateLevel } from "@runtime/plugins/bubble-pop/grid";

describe("hex grid", () => {
  it("uses alternating row lengths", () => {
    expect(rowLen(0, 11)).toBe(11);
    expect(rowLen(1, 11)).toBe(10);
  });

  it("neighbour relation is symmetric", () => {
    const rows = 8;
    for (let r = 0; r < rows; r++)
      for (let c = 0; c < rowLen(r, 11); c++)
        for (const n of neighbors(r, c, rows, 11))
          expect(neighbors(n.r, n.c, rows, 11).some((m) => m.r === r && m.c === c)).toBe(true);
  });

  it("round-trips strings", () => {
    const rows = ["01234012340", "X.........", "22222222222"];
    expect(HexGrid.fromStrings(rows, 11, 10).toStrings()).toEqual(rows);
  });

  it("finds same-colour clusters", () => {
    const g = HexGrid.fromStrings(["00011111111", "0........."], 11, 6);
    expect(g.cluster(0, 0).length).toBe(4);
    expect(g.cluster(0, 5).length).toBe(8);
  });

  it("detects floating bubbles", () => {
    const g = HexGrid.fromStrings(["0..........", "..........", "....1......"], 11, 6);
    expect(g.floating()).toEqual([{ r: 2, c: 4 }]);
  });

  it("stones are not part of colour clusters", () => {
    const g = HexGrid.fromStrings(["0X0........"], 11, 4);
    expect(g.cluster(0, 0).length).toBe(1);
    expect(g.get(0, 1)).toBe(STONE);
    expect(g.get(5, 5)).toBe(EMPTY);
  });

  it("geometry maps centres back to cells", () => {
    const geo = new GridGeometry(30, 118, 30, 11);
    for (const [r, c] of [[0, 0], [1, 3], [4, 10], [7, 9]]) {
      const p = geo.center(r, c, 2);
      expect(geo.cellAt(p.x, p.y, 2)).toEqual({ r, c });
    }
  });

  it("validates levels", () => {
    const ok = { index: 0, name: "t", cols: 11, grid: ["00011122200", "0011122200"], colors: [0, 1, 2],
      descent_interval: 10, shot_limit: 0, star_thresholds: [1, 2, 3] };
    expect(validateLevel(ok)).toEqual([]);
    expect(validateLevel({ ...ok, grid: ["0001112220", "0011122200"] })[0]).toMatch(/length/);
    expect(validateLevel({ ...ok, grid: ["0..........", "..........", "....1......"], colors: [0, 1] }).join()).toMatch(/floating/);
  });
});
