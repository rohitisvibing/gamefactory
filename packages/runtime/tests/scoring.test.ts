import { describe, expect, it } from "vitest";
import { Lives, ScoreKeeper, seededRandom } from "@runtime/core/scoring";

const rules = { pop_points: 10, drop_points: 20, combo_step: 0.5, level_clear_bonus: 500, remaining_shot_bonus: 25 };

describe("scoring", () => {
  it("awards pop and drop points with a combo multiplier", () => {
    const s = new ScoreKeeper(rules);
    expect(s.scoreShot(3, 0)).toBe(30);
    expect(s.scoreShot(3, 2)).toBe(Math.round((30 + 40) * 1.5));
    expect(s.combo).toBe(2);
    expect(s.scoreShot(0, 0)).toBe(0);
    expect(s.combo).toBe(0);
  });

  it("ignores invalid point values", () => {
    const s = new ScoreKeeper(rules);
    s.add(Number.NaN);
    s.add(-5);
    s.add(12.4);
    expect(s.score).toBe(12);
  });

  it("computes level clear bonus and stars", () => {
    const s = new ScoreKeeper(rules);
    expect(s.levelClearBonus(10, 30)).toBe(500 + 20 * 25);
    expect(s.stars(250, [100, 200, 300])).toBe(2);
  });

  it("lives run out", () => {
    const l = new Lives(2, 3);
    expect(l.lose()).toBe(true);
    expect(l.lose()).toBe(false);
    expect(l.alive).toBe(false);
  });

  it("seeded random is deterministic", () => {
    const a = seededRandom(42);
    const b = seededRandom(42);
    expect([a(), a(), a()]).toEqual([b(), b(), b()]);
  });
});
