/** Minimal UI helpers. Buttons are registered with the TestBridge so QA can click them with a real pointer. */
import Phaser from "phaser";
import { sfx } from "./audio";
import { bridge } from "./bridge";

export type ButtonOptions = {
  /** Stable id QA uses to find the button: "start", "restart", "next", "menu", "resume", ... */
  id: string;
  width?: number;
  height?: number;
  fontSize?: number;
  fontFamily?: string;
  fill?: number;
  hoverFill?: number;
  textColor?: string;
  /** Pin to the camera (default true). */
  fixed?: boolean;
};

export const DEFAULT_FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";

/** A rounded rectangular button centred on (x, y). Returns its container (destroy it to remove the button). */
export function button(scene: Phaser.Scene, x: number, y: number, label: string, onClick: () => void,
                       opts: ButtonOptions): Phaser.GameObjects.Container {
  const w = opts.width ?? 260;
  const h = opts.height ?? 64;
  const fill = opts.fill ?? 0x2b6cff;
  const hover = opts.hoverFill ?? 0x4a84ff;
  const bg = scene.add.graphics();
  const draw = (color: number) => {
    bg.clear();
    bg.fillStyle(0x000000, 0.35).fillRoundedRect(-w / 2 + 3, -h / 2 + 5, w, h, 14);
    bg.fillStyle(color, 1).fillRoundedRect(-w / 2, -h / 2, w, h, 14);
    bg.lineStyle(2, 0xffffff, 0.35).strokeRoundedRect(-w / 2, -h / 2, w, h, 14);
  };
  draw(fill);
  const text = scene.add.text(0, 0, label, {
    fontFamily: opts.fontFamily ?? DEFAULT_FONT, fontSize: `${opts.fontSize ?? 28}px`, color: opts.textColor ?? "#ffffff",
    fontStyle: "bold",
  }).setOrigin(0.5);
  const c = scene.add.container(x, y, [bg, text]).setSize(w, h).setDepth(1000);
  if (opts.fixed !== false) c.setScrollFactor(0);
  c.setInteractive({ useHandCursor: true });
  c.on("pointerover", () => draw(hover));
  c.on("pointerout", () => draw(fill));
  c.on("pointerup", () => {
    sfx("click");
    onClick();
  });
  bridge.setButton(opts.id, { x: x - w / 2, y: y - h / 2, w, h });
  c.once(Phaser.GameObjects.Events.DESTROY, () => {
    const b = bridge.buttons[opts.id];
    if (b && b.x === x - w / 2 && b.y === y - h / 2) bridge.removeButton(opts.id);
  });
  return c;
}

/** Outlined, camera-fixed text. */
export function label(scene: Phaser.Scene, x: number, y: number, text: string, size = 28, color = "#ffffff",
                      originX = 0.5): Phaser.GameObjects.Text {
  return scene.add.text(x, y, text, {
    fontFamily: DEFAULT_FONT, fontSize: `${size}px`, color, fontStyle: "bold", stroke: "#000000",
    strokeThickness: Math.max(2, Math.round(size / 7)), align: "center",
  }).setOrigin(originX, 0.5).setScrollFactor(0).setDepth(900);
}

/** A translucent full-screen panel (for pause / game over / victory screens). */
export function overlay(scene: Phaser.Scene, alpha = 0.6): Phaser.GameObjects.Rectangle {
  const { width, height } = scene.scale;
  return scene.add.rectangle(width / 2, height / 2, width, height, 0x000000, alpha).setScrollFactor(0).setDepth(800);
}
