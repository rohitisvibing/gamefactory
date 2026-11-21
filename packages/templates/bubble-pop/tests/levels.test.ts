// Validates every generated level with the runtime's own grid logic (QA: level_validation).
import { describe, expect, it } from "vitest";
import { validateLevel, type LevelData } from "@runtime/plugins/bubble-pop/grid";
import config from "../src/generated/game.json";
import levelSet from "../src/generated/levels.json";

const levels = levelSet.levels as LevelData[];

describe("generated levels", () => {
  it("has the number of levels in the specification", () => {
    expect(levels.length).toBe(config.spec.level_count);
  });
  it("indexes levels sequentially", () => {
    levels.forEach((l, i) => expect(l.index).toBe(i));
  });
  for (const level of levels) {
    it(`level ${level.index + 1} (${level.name}) is valid`, () => {
      expect(validateLevel(level)).toEqual([]);
    });
  }
});
