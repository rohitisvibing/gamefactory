// Example generated game ("Star Catcher") showing correct @gameforge/kit usage.
import type { GameDefinition } from "@kit";
import { CONTROLS, HEIGHT, LEVELS, TITLE, WIDTH } from "./config";
import { BootScene, EndScene, MenuScene, PlayScene } from "./scenes";

export const game: GameDefinition = {
  title: TITLE,
  width: WIDTH,
  height: HEIGHT,
  backgroundColor: "#0b1030",
  physics: { default: "arcade", arcade: { gravity: { x: 0, y: 0 }, debug: false } },
  scenes: [BootScene, MenuScene, PlayScene, EndScene],
  levelCount: LEVELS.length,
  controls: CONTROLS,
};
