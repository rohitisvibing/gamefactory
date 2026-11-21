/** Shared scene flow: Boot (asset loading) -> Menu -> <genre play scene> -> Result (game over / victory). */
import Phaser from "phaser";
import type { SynthAudio } from "./audio";
import type { TestBridge } from "./bridge";
import type { SaveState } from "./save";
import { GAME_HEIGHT, GAME_WIDTH, type GameConfig } from "./types";
import { drawBackground, makeButton, textStyle } from "./ui";

export type Services = {
  config: GameConfig;
  levels: any[];
  hooks: any;
  save: SaveState;
  audio: SynthAudio;
  bridge: TestBridge;
  playScene: string;
};

export function services(scene: Phaser.Scene): Services {
  return scene.registry.get("services") as Services;
}

export class BootScene extends Phaser.Scene {
  constructor() {
    super("boot");
  }

  preload(): void {
    const { config, bridge } = services(this);
    bridge.set({ status: "booting", scene: "boot" });
    const bar = this.add.rectangle(GAME_WIDTH / 2 - 200, GAME_HEIGHT / 2, 4, 18, 0xffffff).setOrigin(0, 0.5);
    this.add.rectangle(GAME_WIDTH / 2, GAME_HEIGHT / 2, 404, 22).setStrokeStyle(2, 0xffffff, 0.6);
    this.add.text(GAME_WIDTH / 2, GAME_HEIGHT / 2 - 50, config.meta.title, textStyle(config, 34)).setOrigin(0.5);
    this.load.on("progress", (v: number) => bar.setSize(Math.max(4, 400 * v), 18));
    const base = config.assets.base_path;
    for (const s of config.assets.spritesheets) {
      this.load.spritesheet(s.key, base + s.file, { frameWidth: s.frameWidth, frameHeight: s.frameHeight });
    }
    for (const a of config.assets.items) this.load.image(a.key, base + a.file);
    const loaded: string[] = [];
    const missing: string[] = [];
    this.load.on("filecomplete", (key: string) => loaded.push(key));
    this.load.on("loaderror", (file: Phaser.Loader.File) => missing.push(file.key));
    this.load.once("complete", () => bridge.set({ assets: { loaded, missing } }));
  }

  create(): void {
    const { bridge } = services(this);
    bridge.ready = true;
    const params = new URLSearchParams(globalThis.location?.search ?? "");
    const start = params.get("level");
    if (start !== null) this.scene.start(services(this).playScene, { level: parseInt(start, 10) || 0, fresh: true });
    else this.scene.start("menu");
  }
}

export class MenuScene extends Phaser.Scene {
  constructor() {
    super("menu");
  }

  create(): void {
    const s = services(this);
    const { config, bridge, save } = s;
    bridge.set({ status: "menu", scene: "menu", isPaused: false, levelCount: s.levels.length });
    drawBackground(this, config, 0.15);
    // ambient floating bubbles
    for (let i = 0; i < 14; i++) {
      const frame = i % 6;
      const img = this.textures.exists("bubbles")
        ? this.add.image(Phaser.Math.Between(40, 680), Phaser.Math.Between(300, 1080), "bubbles", frame)
        : this.add.circle(Phaser.Math.Between(40, 680), Phaser.Math.Between(300, 1080), 30,
            Phaser.Display.Color.HexStringToColor(config.art.palette.bubble_colors[frame]).color);
      const sc = Phaser.Math.FloatBetween(0.25, 0.6);
      img.setScale(sc).setAlpha(0.55);
      this.tweens.add({ targets: img, y: -80, duration: Phaser.Math.Between(7000, 14000), repeat: -1,
        delay: Phaser.Math.Between(0, 6000), onRepeat: () => img.setX(Phaser.Math.Between(40, 680)).setY(1120) });
      this.tweens.add({ targets: img, x: `+=${Phaser.Math.Between(20, 50)}`, yoyo: true, repeat: -1,
        duration: Phaser.Math.Between(1500, 2600), ease: "Sine.easeInOut" });
    }
    const title = this.add.text(GAME_WIDTH / 2, 250, config.meta.title,
      textStyle(config, 64, undefined, { align: "center", wordWrap: { width: 640 }, strokeThickness: 8 })).setOrigin(0.5);
    this.tweens.add({ targets: title, y: 262, yoyo: true, repeat: -1, duration: 1800, ease: "Sine.easeInOut" });
    this.add.text(GAME_WIDTH / 2, 380, config.spec.theme, textStyle(config, 24, config.art.palette.accent)).setOrigin(0.5);
    const data = save.get();
    makeButton(this, config, bridge, "play", GAME_WIDTH / 2, 560, "PLAY", () => {
      s.audio.click();
      this.scene.start(s.playScene, { level: 0, fresh: true });
    }, { w: 340, h: 92, size: 40 });
    if (data.unlockedLevel > 0 && data.unlockedLevel < s.levels.length) {
      makeButton(this, config, bridge, "continue", GAME_WIDTH / 2, 680, `CONTINUE · LV ${data.unlockedLevel + 1}`, () => {
        s.audio.click();
        this.scene.start(s.playScene, { level: data.unlockedLevel, fresh: true });
      }, { w: 380, h: 72, size: 26, secondary: true });
    }
    this.add.text(GAME_WIDTH / 2, 800, `${s.levels.length} levels · best ${data.bestScore}`,
      textStyle(config, 24)).setOrigin(0.5);
    this.add.text(GAME_WIDTH / 2, 960, config.spec.controls.join("\n"),
      textStyle(config, 18, undefined, { align: "center", strokeThickness: 3 })).setOrigin(0.5).setAlpha(0.85);
    this.add.text(GAME_WIDTH - 12, GAME_HEIGHT - 12, `build v${config.meta.build_version} · GameForge`,
      textStyle(config, 14, undefined, { strokeThickness: 2 })).setOrigin(1, 1).setAlpha(0.6);
  }
}

export class ResultScene extends Phaser.Scene {
  constructor() {
    super("result");
  }

  create(data: { victory: boolean; score: number; level: number }): void {
    const s = services(this);
    const { config, bridge, save } = s;
    bridge.set({ status: data.victory ? "victory" : "game_over", scene: "result", isPaused: false, isBusy: false });
    save.update({ bestScore: Math.max(save.get().bestScore, data.score) });
    drawBackground(this, config, 0.45);
    if (data.victory) s.audio.levelUp();
    else s.audio.lose();
    const head = this.add.text(GAME_WIDTH / 2, 300, data.victory ? "YOU WIN!" : "GAME OVER",
      textStyle(config, 76, data.victory ? config.art.palette.accent : "#ff6b6b", { strokeThickness: 10 })).setOrigin(0.5);
    head.setScale(0.2);
    this.tweens.add({ targets: head, scale: 1, duration: 600, ease: "Back.easeOut" });
    this.add.text(GAME_WIDTH / 2, 430, data.victory ? `All ${s.levels.length} levels cleared` : `Reached level ${data.level + 1}`,
      textStyle(config, 28)).setOrigin(0.5);
    this.add.text(GAME_WIDTH / 2, 510, `Score ${data.score}`, textStyle(config, 48)).setOrigin(0.5);
    this.add.text(GAME_WIDTH / 2, 570, `Best ${save.get().bestScore}`, textStyle(config, 26)).setOrigin(0.5);
    makeButton(this, config, bridge, "play_again", GAME_WIDTH / 2, 720, "PLAY AGAIN", () => {
      s.audio.click();
      this.scene.start(s.playScene, { level: data.victory ? 0 : data.level, fresh: true });
    });
    makeButton(this, config, bridge, "menu", GAME_WIDTH / 2, 830, "MENU", () => {
      s.audio.click();
      this.scene.start("menu");
    }, { secondary: true, w: 240 });
  }
}
