/** Generated game configuration (src/generated/game.json), produced by the Assembly agent. */

export type Palette = {
  background_top: string;
  background_bottom: string;
  ui_panel: string;
  ui_text: string;
  accent: string;
  bubble_colors: string[];
  bubble_color_names: string[];
};

export type AssetItem = { key: string; file: string; kind: string; width: number; height: number; provenance?: string };
export type SpriteSheet = { key: string; file: string; frameWidth: number; frameHeight: number; frames: number };

export type ScoringRules = {
  pop_points: number;
  drop_points: number;
  combo_step: number;
  level_clear_bonus: number;
  remaining_shot_bonus: number;
};

export type PowerUpDesign = {
  id: "bomb" | "rainbow" | "lightning" | "fireball";
  name: string;
  description: string;
  spawn_chance: number;
  unlock_level: number;
};

export type MechanicsConfig = {
  template: string;
  grid_cols: number;
  bubble_radius: number;
  max_rows: number;
  shooter_speed: number;
  min_aim_angle_deg: number;
  snap_tolerance: number;
  min_cluster: number;
  lives: number;
  scoring: ScoringRules;
  power_ups: PowerUpDesign[];
  danger_row: number;
  swap_enabled: boolean;
  aim_guide_segments: number;
  custom_hooks: boolean;
};

export type GameConfig = {
  meta: {
    title: string;
    project_id: string;
    build_version: number;
    template: string;
    generated_at: string;
    asset_provenance: string;
    strategy: string;
  };
  spec: {
    title: string;
    pitch: string;
    theme: string;
    controls: string[];
    level_count: number;
    difficulty: string;
  };
  art: { palette: Palette; font_family: string; motifs: string[] };
  assets: { base_path: string; items: AssetItem[]; spritesheets: SpriteSheet[] };
  mechanics: MechanicsConfig;
};

export const GAME_WIDTH = 720;
export const GAME_HEIGHT = 1080;
