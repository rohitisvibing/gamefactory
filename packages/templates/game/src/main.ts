// GameForge entry point: boots the generated game (src/game) with the thin @gameforge/kit layer.
import { boot } from "@kit";
import { game } from "./game/index";

boot(game);
