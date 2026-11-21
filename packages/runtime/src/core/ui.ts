import Phaser from "phaser";
import type { TestBridge } from "./bridge";
import { GAME_HEIGHT, GAME_WIDTH, type GameConfig } from "./types";

export function hexNum(hex: string): number {
  return parseInt(hex.replace("#", ""), 16);
}

export function fontStack(cfg: GameConfig): string {
  return `"${cfg.art.font_family}", "Trebuchet MS", "Segoe UI", system-ui, sans-serif`;
}

export function textStyle(cfg: GameConfig, size: number, color?: string, extra: Phaser.Types.GameObjects.Text.TextStyle = {}) {
  return {
    fontFamily: fontStack(cfg),
    fontSize: `${size}px`,
    color: color ?? cfg.art.palette.ui_text,
    fontStyle: "bold",
    stroke: "#00000088",
    strokeThickness: Math.max(2, Math.round(size / 10)),
    ...extra,
  } as Phaser.Types.GameObjects.Text.TextStyle;
}

export function drawBackground(scene: Phaser.Scene, cfg: GameConfig, dim = 0): void {
  if (scene.textures.exists("background")) {
    scene.add.image(GAME_WIDTH / 2, GAME_HEIGHT / 2, "background").setDisplaySize(GAME_WIDTH, GAME_HEIGHT);
  } else {
    const g = scene.add.graphics();
    const top = Phaser.Display.Color.HexStringToColor(cfg.art.palette.background_top);
    const bot = Phaser.Display.Color.HexStringToColor(cfg.art.palette.background_bottom);
    for (let i = 0; i < 64; i++) {
      const c = Phaser.Display.Color.Interpolate.ColorWithColor(top, bot, 64, i);
      g.fillStyle(Phaser.Display.Color.GetColor(c.r, c.g, c.b), 1);
      g.fillRect(0, (GAME_HEIGHT / 64) * i, GAME_WIDTH, GAME_HEIGHT / 64 + 1);
    }
  }
  if (dim > 0) scene.add.rectangle(GAME_WIDTH / 2, GAME_HEIGHT / 2, GAME_WIDTH, GAME_HEIGHT, 0x000000, dim);
}

export function makeButton(
  scene: Phaser.Scene,
  cfg: GameConfig,
  bridge: TestBridge,
  id: string,
  x: number,
  y: number,
  label: string,
  onClick: () => void,
  opts: { w?: number; h?: number; size?: number; secondary?: boolean } = {},
): Phaser.GameObjects.Container {
  const w = opts.w ?? 300;
  const h = opts.h ?? 76;
  const pal = cfg.art.palette;
  const g = scene.add.graphics();
  const fill = opts.secondary ? hexNum(pal.ui_panel) : hexNum(pal.accent);
  const draw = (hover: boolean) => {
    g.clear();
    g.fillStyle(0x000000, 0.35);
    g.fillRoundedRect(-w / 2 + 4, -h / 2 + 7, w, h, h / 2);
    g.fillStyle(fill, 1);
    g.fillRoundedRect(-w / 2, -h / 2, w, h, h / 2);
    g.fillStyle(0xffffff, hover ? 0.28 : 0.16);
    g.fillRoundedRect(-w / 2 + 8, -h / 2 + 6, w - 16, h * 0.38, h * 0.2);
    g.lineStyle(3, 0xffffff, 0.55);
    g.strokeRoundedRect(-w / 2, -h / 2, w, h, h / 2);
  };
  draw(false);
  const t = scene.add.text(0, 2, label, textStyle(cfg, opts.size ?? 32)).setOrigin(0.5);
  const c = scene.add.container(x, y, [g, t]).setSize(w, h).setInteractive({ useHandCursor: true });
  c.on("pointerover", () => {
    draw(true);
    scene.tweens.add({ targets: c, scale: 1.05, duration: 120 });
  });
  c.on("pointerout", () => {
    draw(false);
    scene.tweens.add({ targets: c, scale: 1, duration: 120 });
  });
  c.on("pointerup", (_p: Phaser.Input.Pointer, _x: number, _y: number, ev: Phaser.Types.Input.EventData) => {
    ev?.stopPropagation?.();
    onClick();
  });
  bridge.buttons[id] = { x: x - w / 2, y: y - h / 2, w, h };
  c.once(Phaser.GameObjects.Events.DESTROY, () => delete bridge.buttons[id]);
  return c;
}

export function floatingText(scene: Phaser.Scene, cfg: GameConfig, x: number, y: number, msg: string, color?: string, size = 30) {
  const t = scene.add.text(x, y, msg, textStyle(cfg, size, color)).setOrigin(0.5).setDepth(50);
  scene.tweens.add({ targets: t, y: y - 70, alpha: 0, duration: 900, ease: "Cubic.easeOut", onComplete: () => t.destroy() });
}
