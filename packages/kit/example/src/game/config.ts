// Pure data/config shared by scenes (keep it import-free to avoid circular imports).
import type { ControlScheme } from "@kit";

export const TITLE = "Star Catcher";
export const WIDTH = 720;
export const HEIGHT = 1080;

export const LEVELS = [
  { name: "Drizzle", target: 8, spawnMs: 900, rockChance: 0.2, speed: 220 },
  { name: "Shower", target: 12, spawnMs: 750, rockChance: 0.3, speed: 280 },
  { name: "Meteor Storm", target: 16, spawnMs: 600, rockChance: 0.4, speed: 340 },
];

export const CONTROLS: ControlScheme = {
  keys: ["ArrowLeft", "ArrowRight", "KeyA", "KeyD"],
  pointer: "drag",
  instructions: ["Move with ← → (or A / D), or drag", "Catch stars, dodge rocks", "P / Esc to pause"],
};
