/**
 * TestBridge: the automation surface QA uses on `window.__GAMEFORGE__`.
 *
 * Games report their state here (status, score, level, lives, progress). QA drives the game with
 * real keyboard / pointer input and reads state back. The only "shortcuts" are explicit debug
 * handlers (debugWin / debugLose / ...) that QA uses to reach end screens; every use is recorded.
 */

export type GameStatus = "booting" | "menu" | "playing" | "paused" | "level_complete" | "game_over" | "victory";

/** How the player controls the game. QA plays the game with exactly these inputs. */
export type ControlScheme = {
  /** Playwright key names the game reacts to during play, e.g. ["ArrowLeft", "ArrowRight", "Space", "KeyW"]. */
  keys: string[];
  /** Pointer usage during play. */
  pointer: "none" | "tap" | "drag" | "aim_release" | "hold";
  /** Human-readable instructions (also shown on the menu). */
  instructions: string[];
};

export type BridgeState = {
  status: GameStatus;
  scene: string;
  score: number;
  /** 1-based current level / stage / wave. */
  level: number;
  levelCount: number;
  lives: number;
  /**
   * A number that changes as the player makes progress or acts (distance travelled, enemies defeated,
   * tiles cleared, moves made, ...). QA uses it to confirm that input has an effect.
   */
  progress: number;
  /** Player position in game coordinates, if the game has a controllable avatar. */
  player: { x: number; y: number } | null;
  /** Any extra game-specific observables (numbers, strings, booleans). */
  custom: Record<string, number | string | boolean>;
  assets: { loaded: string[]; missing: string[] };
  errors: string[];
  debugUsed: string[];
  fps: number;
  frames: number;
};

type Rect = { x: number; y: number; w: number; h: number };

export class TestBridge {
  ready = false;
  version = "2";
  title = "";
  controls: ControlScheme = { keys: [], pointer: "none", instructions: [] };
  state: BridgeState = {
    status: "booting", scene: "boot", score: 0, level: 1, levelCount: 1, lives: 0, progress: 0, player: null,
    custom: {}, assets: { loaded: [], missing: [] }, errors: [], debugUsed: [], fps: 0, frames: 0,
  };
  buttons: Record<string, Rect> = {};
  canvas: HTMLCanvasElement | null = null;
  gameWidth = 800;
  gameHeight = 600;
  private handlers: Record<string, (...args: any[]) => unknown> = {};

  set(patch: Partial<BridgeState>): void {
    Object.assign(this.state, patch);
  }

  getState(): BridgeState {
    return JSON.parse(JSON.stringify(this.state));
  }

  register(name: string, fn: (...args: any[]) => unknown): void {
    this.handlers[name] = fn;
  }

  has(name: string): boolean {
    return name in this.handlers;
  }

  handlerNames(): string[] {
    return Object.keys(this.handlers);
  }

  call(name: string, ...args: any[]): unknown {
    const fn = this.handlers[name];
    if (!fn) throw new Error(`bridge handler '${name}' not registered (scene ${this.state.scene})`);
    if (name.startsWith("debug")) this.state.debugUsed.push(name);
    return fn(...args);
  }

  setButton(id: string, rect: Rect): void {
    this.buttons[id] = rect;
  }

  removeButton(id: string): void {
    delete this.buttons[id];
  }

  /** Game coordinates -> page (client) coordinates, for real pointer events. */
  gameToClient(x: number, y: number): { x: number; y: number } {
    const r = this.canvas?.getBoundingClientRect();
    if (!r) return { x, y };
    return { x: r.left + (x * r.width) / this.gameWidth, y: r.top + (y * r.height) / this.gameHeight };
  }

  buttonCenter(id: string): { x: number; y: number } | null {
    const b = this.buttons[id];
    return b ? this.gameToClient(b.x + b.w / 2, b.y + b.h / 2) : null;
  }
}

export function installBridge(): TestBridge {
  const g = globalThis as any;
  if (!g.__GAMEFORGE__) g.__GAMEFORGE__ = new TestBridge();
  return g.__GAMEFORGE__ as TestBridge;
}

/** The bridge singleton. */
export const bridge: TestBridge = installBridge();
