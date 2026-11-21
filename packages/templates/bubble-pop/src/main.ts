// Entry point generated from the GameForge bubble-pop template.
import { createGame } from "@runtime/core/shell";
import { bubblePop } from "@runtime/plugins/bubble-pop";
import type { GameConfig } from "@runtime/core/types";
import config from "./generated/game.json";
import levelSet from "./generated/levels.json";
import hooks from "./generated/hooks";

// Optional web font (ignored when offline; a system font stack is used as fallback).
try {
  const font = (config as GameConfig).art.font_family;
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = `https://fonts.googleapis.com/css2?family=${encodeURIComponent(font)}:wght@600;700&display=swap`;
  if (navigator.onLine && !new URLSearchParams(location.search).has("offline")) document.head.appendChild(link);
} catch {
  /* ignore */
}

createGame({
  parent: "game",
  config: config as GameConfig,
  levels: levelSet.levels,
  hooks,
  plugin: bubblePop,
});
