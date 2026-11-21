// Contract tests for the generated gameplay hooks (owner: Mechanics agent).
import { describe, expect, it } from "vitest";
import hooks from "../src/generated/hooks";
import { seededRandom } from "@runtime/core/scoring";
import type { HookContext } from "@runtime/plugins/bubble-pop/hooks-api";

const ctx = (over: Partial<HookContext> = {}): HookContext => ({
  level: 2, score: 1000, combo: 2, shotsFired: 12, bubblesRemaining: 40, random: seededRandom(1), ...over,
});

describe("generated hooks", () => {
  it("scoreForPop returns finite, non-negative points", () => {
    for (const popped of [0, 3, 6, 12]) {
      const v = hooks.scoreForPop?.(ctx(), { popped, dropped: 2, color: 1, basePoints: popped * 10 + 40, powerUp: "none" }) ?? 0;
      expect(Number.isFinite(v)).toBe(true);
      expect(v).toBeGreaterThanOrEqual(0);
    }
  });
  it("pickNextColor stays within the available colours", () => {
    for (let lvl = 0; lvl < 6; lvl++) {
      const v = hooks.pickNextColor?.(ctx({ level: lvl }), [1, 3, 4], 3) ?? 3;
      expect([1, 3, 4]).toContain(v);
    }
  });
  it("levelClearBonus is finite", () => {
    const v = hooks.levelClearBonus?.(ctx(), 30) ?? 0;
    expect(Number.isFinite(v)).toBe(true);
  });
});
