/** boot(): create the Phaser game from a generated GameDefinition and wire up QA instrumentation. */
import Phaser from "phaser";
import { bridge, type ControlScheme } from "./bridge";
import { setSaveNamespace } from "./save";

export type GameDefinition = {
  title: string;
  /** Logical resolution. The canvas is scaled to fit the window, preserving aspect ratio. */
  width: number;
  height: number;
  backgroundColor?: string;
  pixelArt?: boolean;
  /** Phaser physics config, e.g. { default: "arcade", arcade: { gravity: { x: 0, y: 900 } } }. */
  physics?: Phaser.Types.Core.PhysicsConfig;
  /** Scene classes. The first one starts automatically. */
  scenes: Phaser.Types.Scenes.SceneType[];
  controls: ControlScheme;
  levelCount: number;
};

export function boot(def: GameDefinition, parent: string | HTMLElement = "game"): Phaser.Game {
  const params = new URLSearchParams(location.search);
  bridge.title = def.title;
  bridge.controls = def.controls;
  bridge.gameWidth = def.width;
  bridge.gameHeight = def.height;
  bridge.set({ levelCount: def.levelCount });
  setSaveNamespace(`gameforge:${def.title}`);
  document.title = def.title;

  const record = (msg: string) => {
    if (bridge.state.errors.length < 50) bridge.state.errors.push(msg.slice(0, 800));
  };
  window.addEventListener("error", (e) => record(`error: ${e.message} @ ${e.filename}:${e.lineno}`));
  window.addEventListener("unhandledrejection", (e) => record(`unhandledrejection: ${String(e.reason)}`));

  const game = new Phaser.Game({
    type: params.get("renderer") === "canvas" ? Phaser.CANVAS : Phaser.AUTO,
    parent,
    width: def.width,
    height: def.height,
    backgroundColor: def.backgroundColor ?? "#000000",
    pixelArt: def.pixelArt ?? false,
    physics: def.physics,
    scene: def.scenes,
    input: { activePointers: 3 },
    audio: { noAudio: true },
    scale: { mode: Phaser.Scale.FIT, autoCenter: Phaser.Scale.CENTER_BOTH },
    banner: false,
  });
  game.events.once(Phaser.Core.Events.READY, () => {
    bridge.canvas = game.canvas;
    bridge.ready = true;
  });
  let frames = 0;
  game.events.on(Phaser.Core.Events.POST_STEP, () => {
    frames += 1;
    if (frames % 15 === 0) bridge.set({ frames, fps: Math.round(game.loop.actualFps) });
  });
  (window as any).__GAME__ = game;
  return game;
}
