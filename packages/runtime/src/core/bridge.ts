/**
 * TestBridge: a small, read-mostly automation surface on `window.__GAMEFORGE__` used by the QA
 * agent's Playwright playtests. Input is still driven through real pointer/keyboard events; the
 * bridge only exposes state, coordinates and a handful of explicit debug controls (which are
 * reported as such in test results).
 */

export type BridgeState = {
  status: "booting" | "menu" | "playing" | "level_complete" | "game_over" | "victory";
  scene: string;
  levelIndex: number;
  levelCount: number;
  score: number;
  lives: number;
  shotsFired: number;
  bubblesRemaining: number;
  floatingCount: number;
  popsTotal: number;
  dropsTotal: number;
  combo: number;
  isPaused: boolean;
  isBusy: boolean;
  currentBubble: string;
  nextBubble: string;
  descent: number;
  assets: { loaded: string[]; missing: string[] };
  hookErrors: string[];
  debugUsed: string[];
  fps: number;
};

type Rect = { x: number; y: number; w: number; h: number };

export class TestBridge {
  ready = false;
  version = "1";
  template = "";
  state: BridgeState = {
    status: "booting", scene: "boot", levelIndex: 0, levelCount: 0, score: 0, lives: 0, shotsFired: 0,
    bubblesRemaining: 0, floatingCount: 0, popsTotal: 0, dropsTotal: 0, combo: 0, isPaused: false, isBusy: false,
    currentBubble: "", nextBubble: "", descent: 0, assets: { loaded: [], missing: [] }, hookErrors: [],
    debugUsed: [], fps: 0,
  };
  buttons: Record<string, Rect> = {};
  private handlers: Record<string, (...args: any[]) => any> = {};
  canvas: HTMLCanvasElement | null = null;
  gameWidth = 720;
  gameHeight = 1080;

  set(patch: Partial<BridgeState>): void {
    Object.assign(this.state, patch);
  }

  getState(): BridgeState {
    return JSON.parse(JSON.stringify(this.state));
  }

  register(name: string, fn: (...args: any[]) => any): void {
    this.handlers[name] = fn;
  }

  call(name: string, ...args: any[]): any {
    const fn = this.handlers[name];
    if (!fn) throw new Error(`bridge handler '${name}' not available in scene ${this.state.scene}`);
    if (name.startsWith("debug")) this.state.debugUsed.push(name);
    return fn(...args);
  }

  /** Convert game coordinates to client (page) coordinates for real pointer events. */
  gameToClient(x: number, y: number): { x: number; y: number } {
    const rect = this.canvas?.getBoundingClientRect();
    if (!rect) return { x, y };
    return { x: rect.left + (x * rect.width) / this.gameWidth, y: rect.top + (y * rect.height) / this.gameHeight };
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
