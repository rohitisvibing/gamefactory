import type { GenrePlugin } from "../../core/shell";
import { BubblePopScene } from "./BubblePopScene";

export const bubblePop: GenrePlugin = { id: "bubble_pop", playSceneKey: "play", PlayScene: BubblePopScene };
export * from "./grid";
export * from "./physics";
export type * from "./hooks-api";
