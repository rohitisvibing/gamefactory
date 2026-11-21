/** GameShell: assembles a Phaser game from a genre plugin + generated config/levels/hooks. */
import Phaser from "phaser";
import { SynthAudio } from "./audio";
import { installBridge } from "./bridge";
import { SaveState } from "./save";
import { BootScene, MenuScene, ResultScene, type Services } from "./scenes";
import { GAME_HEIGHT, GAME_WIDTH, type GameConfig } from "./types";

export interface GenrePlugin {
  id: string;
  playSceneKey: string;
  PlayScene: new () => Phaser.Scene;
}

export type ShellOptions = {
  parent: string | HTMLElement;
  config: GameConfig;
  levels: any[];
  hooks: unknown;
  plugin: GenrePlugin;
};

export function createGame(opts: ShellOptions): Phaser.Game {
  const bridge = installBridge();
  bridge.template = opts.plugin.id;
  bridge.gameWidth = GAME_WIDTH;
  bridge.gameHeight = GAME_HEIGHT;
  const params = new URLSearchParams(globalThis.location?.search ?? "");
  const save = new SaveState(`gameforge:${opts.config.meta.project_id}`);
  const audio = new SynthAudio();
  audio.muted = save.get().muted || params.has("mute");
  const services: Services = {
    config: opts.config,
    levels: opts.levels,
    hooks: opts.hooks ?? {},
    save,
    audio,
    bridge,
    playScene: opts.plugin.playSceneKey,
  };
  const game = new Phaser.Game({
    type: params.get("renderer") === "canvas" ? Phaser.CANVAS : Phaser.AUTO,
    parent: opts.parent,
    width: GAME_WIDTH,
    height: GAME_HEIGHT,
    backgroundColor: opts.config.art.palette.background_bottom,
    scale: { mode: Phaser.Scale.FIT, autoCenter: Phaser.Scale.CENTER_BOTH },
    render: { antialias: true, pixelArt: false },
    input: { activePointers: 2 },
    scene: [BootScene, MenuScene, opts.plugin.PlayScene, ResultScene],
    callbacks: {
      preBoot: (g) => {
        g.registry.set("services", services);
      },
      postBoot: (g) => {
        bridge.canvas = g.canvas;
      },
    },
  });
  let frames = 0;
  let last = performance.now();
  game.events.on(Phaser.Core.Events.POST_RENDER, () => {
    frames++;
    const now = performance.now();
    if (now - last >= 1000) {
      bridge.set({ fps: Math.round((frames * 1000) / (now - last)) });
      frames = 0;
      last = now;
    }
  });
  return game;
}
