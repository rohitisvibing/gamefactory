/** Generated art: every image listed in src/generated/assets.json is preloaded under its key. */
import Phaser from "phaser";
import manifest from "../generated/assets.json";
import { bridge } from "./bridge";

export type AssetInfo = {
  key: string;
  file: string;
  kind: string;
  width: number;
  height: number;
  description: string;
};

type Manifest = { basePath: string; items: AssetInfo[] };

const M = manifest as unknown as Manifest;

/** All generated assets by key. Sizes are the native pixel size of each image. */
export const ASSETS: Readonly<Record<string, AssetInfo>> = Object.fromEntries(M.items.map((a) => [a.key, a]));

export function assetKeys(): string[] {
  return M.items.map((a) => a.key);
}

/**
 * Queue every generated asset on `scene.load`. Call from a preload() method. Missing files are reported to
 * QA and replaced with a visible placeholder texture so the game keeps running.
 */
export function preloadAssets(scene: Phaser.Scene): void {
  const missing = new Set<string>();
  scene.load.on(Phaser.Loader.Events.FILE_LOAD_ERROR, (file: Phaser.Loader.File) => {
    missing.add(String(file.key));
  });
  scene.load.once(Phaser.Loader.Events.COMPLETE, () => {
    const loaded: string[] = [];
    for (const a of M.items) {
      if (missing.has(a.key) || !scene.textures.exists(a.key)) {
        missing.add(a.key);
        placeholder(scene, a);
      } else {
        loaded.push(a.key);
      }
    }
    bridge.set({ assets: { loaded, missing: [...missing] } });
  });
  for (const a of M.items) {
    if (!scene.textures.exists(a.key)) scene.load.image(a.key, M.basePath + a.file);
  }
}

function placeholder(scene: Phaser.Scene, a: AssetInfo): void {
  if (scene.textures.exists(a.key)) scene.textures.remove(a.key);
  const g = scene.make.graphics({ x: 0, y: 0 }, false);
  g.fillStyle(0xff00ff, 1).fillRect(0, 0, a.width, a.height);
  g.lineStyle(2, 0x000000, 1).strokeRect(1, 1, a.width - 2, a.height - 2);
  g.generateTexture(a.key, a.width, a.height);
  g.destroy();
}
