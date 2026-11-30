/**
 * @gameforge/kit: a deliberately thin, genre-agnostic layer over Phaser 3.
 * It provides boot/scaling, generated-asset loading, buttons/labels, synth SFX, persistence and the
 * QA TestBridge. All gameplay (scenes, rules, entities, controls, levels) is written per game.
 */
import { bridge, type BridgeState, type GameStatus } from "./bridge";

export { bridge, type BridgeState, type ControlScheme, type GameStatus } from "./bridge";
export { boot, type GameDefinition } from "./boot";
export { ASSETS, assetKeys, preloadAssets, type AssetInfo } from "./assets";
export { button, label, overlay, DEFAULT_FONT, type ButtonOptions } from "./ui";
export { sfx, tone, setMuted, isMuted, type SfxName } from "./audio";
export { loadData, saveData } from "./save";

/** Report observable game state to QA (call whenever score/level/lives/progress/player change). */
export function report(patch: Partial<Omit<BridgeState, "assets" | "errors" | "debugUsed" | "fps" | "frames">>): void {
  bridge.set(patch);
}

/** Set the high-level status. Call on every screen change (menu, playing, paused, level_complete, ...). */
export function setStatus(status: GameStatus, scene?: string): void {
  bridge.set(scene ? { status, scene } : { status });
}

/**
 * Register a QA debug control. Required: "debugWin" (finish the current level; on the last level -> victory)
 * and "debugLose" (end the run -> game over). Re-register from the scene that is currently active.
 */
export function onDebug(name: "debugWin" | "debugLose" | `debug${string}`, fn: (...args: any[]) => unknown): void {
  bridge.register(name, fn);
}
