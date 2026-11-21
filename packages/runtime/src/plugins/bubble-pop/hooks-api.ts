/**
 * Bubble Pop typed extension API.
 *
 * The Mechanics agent generates `src/generated/hooks.ts` implementing `BubblePopHooks`.
 * Hooks are pure functions; the runtime sanitises every return value and isolates exceptions,
 * so a faulty hook can degrade gameplay but cannot crash the game loop.
 */

export interface HookContext {
  /** 0-based level index. */
  readonly level: number;
  readonly score: number;
  /** Consecutive shots that popped at least one bubble. */
  readonly combo: number;
  readonly shotsFired: number;
  readonly bubblesRemaining: number;
  /** Deterministic seeded random number in [0, 1). */
  random(): number;
}

export interface PopEvent {
  readonly popped: number;
  readonly dropped: number;
  /** Palette colour index of the popped cluster (-1 for power-up blasts). */
  readonly color: number;
  /** Points computed by the standard scoring rules (already includes the combo multiplier). */
  readonly basePoints: number;
  readonly powerUp: "none" | "bomb" | "rainbow" | "lightning" | "fireball";
}

export interface BubblePopHooks {
  /** Final points awarded for a pop event. Default: `ev.basePoints`. */
  scoreForPop?(ctx: HookContext, ev: PopEvent): number;
  /** Choose the next shooter colour among colours still on the board. Default: `suggested`. */
  pickNextColor?(ctx: HookContext, available: readonly number[], suggested: number): number;
  /** Called when a level starts; may return a short banner message. */
  onLevelStart?(ctx: HookContext): string | void;
  /** Extra bonus added on level clear. */
  levelClearBonus?(ctx: HookContext, shotsUsed: number): number;
}
