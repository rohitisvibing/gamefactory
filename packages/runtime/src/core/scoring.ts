/** Score keeping with combo multipliers - pure logic. */
import type { ScoringRules } from "./types";

export class ScoreKeeper {
  score = 0;
  combo = 0;
  popsTotal = 0;
  dropsTotal = 0;

  constructor(private readonly rules: ScoringRules) {}

  multiplier(): number {
    return 1 + this.combo * this.rules.combo_step;
  }

  /** Base points for a shot result (before hooks). Updates the combo counter. */
  scoreShot(popped: number, dropped: number): number {
    if (popped === 0 && dropped === 0) {
      this.combo = 0;
      return 0;
    }
    const base = popped * this.rules.pop_points + dropped * this.rules.drop_points;
    const pts = Math.round(base * this.multiplier());
    this.combo += 1;
    this.popsTotal += popped;
    this.dropsTotal += dropped;
    return pts;
  }

  add(points: number): void {
    if (Number.isFinite(points) && points > 0) this.score += Math.round(points);
  }

  levelClearBonus(shotsUsed: number, shotLimit: number): number {
    const remaining = shotLimit > 0 ? Math.max(0, shotLimit - shotsUsed) : 0;
    return this.rules.level_clear_bonus + remaining * this.rules.remaining_shot_bonus;
  }

  stars(levelScore: number, thresholds: number[]): number {
    return thresholds.filter((t) => levelScore >= t).length;
  }
}

export class Lives {
  constructor(public current: number, public readonly max: number) {}
  lose(): boolean {
    this.current = Math.max(0, this.current - 1);
    return this.current > 0;
  }
  get alive(): boolean {
    return this.current > 0;
  }
}

/** Deterministic PRNG (mulberry32) so runs are reproducible for QA. */
export function seededRandom(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
