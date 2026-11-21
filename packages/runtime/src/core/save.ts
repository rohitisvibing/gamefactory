/** Save state persisted to localStorage (namespaced per project). Fails soft when storage is blocked. */

export type SaveData = { unlockedLevel: number; bestScore: number; muted: boolean; levelStars: Record<number, number> };

const DEFAULTS: SaveData = { unlockedLevel: 0, bestScore: 0, muted: false, levelStars: {} };

export class SaveState {
  private data: SaveData;
  constructor(private readonly key: string) {
    this.data = { ...DEFAULTS };
    try {
      const raw = globalThis.localStorage?.getItem(key);
      if (raw) this.data = { ...DEFAULTS, ...JSON.parse(raw) };
    } catch {
      /* storage unavailable */
    }
  }
  get(): SaveData {
    return this.data;
  }
  update(patch: Partial<SaveData>): void {
    this.data = { ...this.data, ...patch };
    try {
      globalThis.localStorage?.setItem(this.key, JSON.stringify(this.data));
    } catch {
      /* ignore */
    }
  }
  recordLevel(index: number, score: number, stars: number): void {
    const levelStars = { ...this.data.levelStars, [index]: Math.max(stars, this.data.levelStars[index] ?? 0) };
    this.update({
      unlockedLevel: Math.max(this.data.unlockedLevel, index + 1),
      bestScore: Math.max(this.data.bestScore, score),
      levelStars,
    });
  }
}
