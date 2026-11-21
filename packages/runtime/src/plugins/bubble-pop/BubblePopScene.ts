import Phaser from "phaser";
import { Lives, ScoreKeeper, seededRandom } from "../../core/scoring";
import { services, type Services } from "../../core/scenes";
import { GAME_HEIGHT, GAME_WIDTH, type PowerUpDesign } from "../../core/types";
import { drawBackground, floatingText, hexNum, makeButton, textStyle } from "../../core/ui";
import { EMPTY, GridGeometry, HexGrid, STONE, type Cell, type LevelData } from "./grid";
import type { BubblePopHooks, HookContext } from "./hooks-api";
import { planBestShot, resolveShot, traceShot, type PhysicsParams, type ShotKind } from "./physics";

type Shot = { color: number; kind: ShotKind };
type SceneData = { level?: number; fresh?: boolean; score?: number; lives?: number };

const SHOOTER_X = GAME_WIDTH / 2;
const SHOOTER_Y = 985;
const GRID_TOP = 118;

export class BubblePopScene extends Phaser.Scene {
  private s!: Services;
  private level!: LevelData;
  private levelIndex = 0;
  private grid!: HexGrid;
  private geom!: GridGeometry;
  private descent = 0;
  private sprites = new Map<string, Phaser.GameObjects.Image | Phaser.GameObjects.Arc>();
  private score!: ScoreKeeper;
  private lives!: Lives;
  private levelStartScore = 0;
  private shotsFired = 0;
  private shotsSinceDescent = 0;
  private current!: Shot;
  private next!: Shot;
  private aimAngle = -Math.PI / 2;
  private busy = false;
  private paused = false;
  private ended = false;
  private timeScale = 1;
  private rand!: () => number;
  private hooks: BubblePopHooks = {};
  private projectile: { obj: Phaser.GameObjects.Image | Phaser.GameObjects.Arc; path: { x: number; y: number }[]; seg: number; t: number; onDone: () => void } | null = null;

  // display objects
  private aimGfx!: Phaser.GameObjects.Graphics;
  private ceiling!: Phaser.GameObjects.Rectangle;
  private currentObj?: Phaser.GameObjects.Image | Phaser.GameObjects.Arc;
  private nextObj?: Phaser.GameObjects.Image | Phaser.GameObjects.Arc;
  private scoreText!: Phaser.GameObjects.Text;
  private livesText!: Phaser.GameObjects.Text;
  private infoText!: Phaser.GameObjects.Text;
  private comboText!: Phaser.GameObjects.Text;
  private pauseLayer?: Phaser.GameObjects.Container;
  private shooter!: Phaser.GameObjects.Image | Phaser.GameObjects.Container;
  private dangerY = 0;

  constructor() {
    super("play");
  }

  init(data: SceneData): void {
    this.s = services(this);
    const m = this.s.config.mechanics;
    this.levelIndex = Math.max(0, Math.min(this.s.levels.length - 1, data.level ?? 0));
    this.level = this.s.levels[this.levelIndex] as LevelData;
    this.score = new ScoreKeeper(m.scoring);
    this.score.score = data.fresh ? 0 : data.score ?? 0;
    this.levelStartScore = this.score.score;
    this.lives = new Lives(data.fresh ? m.lives : data.lives ?? m.lives, m.lives);
    this.hooks = (this.s.hooks ?? {}) as BubblePopHooks;
    this.rand = seededRandom(1000 + this.levelIndex * 7919);
    this.descent = 0;
    this.shotsFired = 0;
    this.shotsSinceDescent = 0;
    this.busy = false;
    this.paused = false;
    this.ended = false;
    this.projectile = null;
    this.sprites = new Map();
    this.pauseLayer = undefined;
  }

  // ------------------------------------------------------------------ setup
  create(): void {
    const { config, bridge } = this.s;
    const m = config.mechanics;
    const R = m.bubble_radius;
    this.geom = new GridGeometry((GAME_WIDTH - m.grid_cols * R * 2) / 2, GRID_TOP, R, m.grid_cols);
    this.grid = HexGrid.fromStrings(this.level.grid, this.level.cols, m.max_rows + 6);
    this.dangerY = this.geom.top + R + m.danger_row * this.geom.rowHeight;
    this.timeScale = this.timeScale || 1;
    this.tweens.timeScale = this.timeScale;
    this.time.timeScale = this.timeScale;

    if (!this.textures.exists("particle")) {
      const g = this.make.graphics({}, false);
      g.fillStyle(0xffffff, 1).fillCircle(8, 8, 8).generateTexture("particle", 16, 16).destroy();
    }

    drawBackground(this, config, 0.1);
    this.ceiling = this.add.rectangle(GAME_WIDTH / 2, 0, GAME_WIDTH, GRID_TOP, hexNum(config.art.palette.ui_panel), 0.92)
      .setOrigin(0.5, 0).setDepth(5);
    this.add.rectangle(GAME_WIDTH / 2, GRID_TOP, GAME_WIDTH, 4, hexNum(config.art.palette.accent), 0.9).setDepth(5)
      .setName("ceilingEdge");
    const danger = this.add.graphics().setDepth(1);
    danger.lineStyle(3, 0xff4d6d, 0.55);
    for (let x = 10; x < GAME_WIDTH; x += 28) danger.lineBetween(x, this.dangerY, x + 14, this.dangerY);

    this.buildHud();
    for (const cell of this.grid.occupied()) this.spawnCellSprite(cell.r, cell.c, true);

    this.aimGfx = this.add.graphics().setDepth(3);
    this.buildShooter();
    this.current = this.rollShot();
    this.next = this.rollShot();
    this.refreshShotsDisplay();

    this.input.mouse?.disableContextMenu();
    this.input.on("pointermove", (p: Phaser.Input.Pointer) => this.aimAt(p.worldX, p.worldY));
    this.input.on("pointerdown", (p: Phaser.Input.Pointer) => this.aimAt(p.worldX, p.worldY));
    this.input.on("pointerup", (p: Phaser.Input.Pointer, over: Phaser.GameObjects.GameObject[]) => {
      if (over.length) return;
      if (p.rightButtonReleased()) return this.swap();
      this.aimAt(p.worldX, p.worldY);
      if (p.worldY < SHOOTER_Y - 20) this.fire();
    });
    this.input.keyboard?.on("keydown-SPACE", () => this.swap());
    this.input.keyboard?.on("keydown-P", () => this.togglePause());
    this.input.keyboard?.on("keydown-ESC", () => this.togglePause());
    this.input.keyboard?.on("keydown-M", () => {
      this.s.audio.muted = !this.s.audio.muted;
      this.s.save.update({ muted: this.s.audio.muted });
    });

    this.registerBridge();
    bridge.set({ status: "playing", scene: "play", levelIndex: this.levelIndex, levelCount: this.s.levels.length,
      isPaused: false, isBusy: false });
    this.syncBridge();

    const banner = this.callHook("onLevelStart", undefined, this.hookCtx());
    this.showBanner(`Level ${this.levelIndex + 1}`, this.level.name, typeof banner === "string" ? banner : undefined);
    this.drawAim();
  }

  private buildHud(): void {
    const { config, bridge } = this.s;
    this.add.text(20, 18, `LV ${this.levelIndex + 1} · ${this.level.name}`, textStyle(config, 24)).setDepth(10);
    this.scoreText = this.add.text(20, 56, "", textStyle(config, 30, config.art.palette.accent)).setDepth(10);
    this.livesText = this.add.text(GAME_WIDTH - 90, 30, "", textStyle(config, 28)).setOrigin(1, 0).setDepth(10);
    this.comboText = this.add.text(GAME_WIDTH / 2 + 60, 60, "", textStyle(config, 24)).setDepth(10);
    this.infoText = this.add.text(GAME_WIDTH - 24, 1040, "", textStyle(config, 22)).setOrigin(1, 0.5).setDepth(10);
    this.add.text(150, 1040, "NEXT", textStyle(config, 18)).setOrigin(0.5).setDepth(10);
    const pause = makeButton(this, config, bridge, "pause", GAME_WIDTH - 44, 52, "II", () => this.togglePause(),
      { w: 64, h: 64, size: 26, secondary: true });
    pause.setDepth(11);
    const swapZone = this.add.zone(150, 990, 110, 110).setInteractive({ useHandCursor: true }).setDepth(12);
    swapZone.on("pointerup", () => this.swap());
    this.updateHud();
  }

  private buildShooter(): void {
    if (this.textures.exists("shooter")) {
      this.shooter = this.add.image(SHOOTER_X, SHOOTER_Y, "shooter").setOrigin(0.5, 0.7).setDisplaySize(150, 150).setDepth(4);
    } else {
      const base = this.add.circle(0, 30, 48, hexNum(this.s.config.art.palette.ui_panel)).setStrokeStyle(4, 0xffffff, 0.6);
      const barrel = this.add.rectangle(0, -10, 34, 90, hexNum(this.s.config.art.palette.accent)).setOrigin(0.5, 1);
      this.shooter = this.add.container(SHOOTER_X, SHOOTER_Y, [barrel, base]).setDepth(4);
    }
  }

  // ------------------------------------------------------------------ sprites
  private textureFor(shot: Shot | number): { key: string; frame?: number; tint?: number } {
    const color = typeof shot === "number" ? shot : shot.color;
    const kind = typeof shot === "number" ? "normal" : shot.kind;
    if (kind !== "normal" && this.textures.exists(`powerup_${kind}`)) return { key: `powerup_${kind}` };
    if (color === STONE) return this.textures.exists("stone") ? { key: "stone" } : { key: "", tint: 0x777777 };
    if (this.textures.exists("bubbles")) return { key: "bubbles", frame: color };
    if (this.textures.exists(`bubble_${color}`)) return { key: `bubble_${color}` };
    return { key: "", tint: hexNum(this.s.config.art.palette.bubble_colors[color] ?? "#ffffff") };
  }

  private makeBubble(x: number, y: number, shot: Shot | number): Phaser.GameObjects.Image | Phaser.GameObjects.Arc {
    const R = this.geom.radius;
    const t = this.textureFor(shot);
    if (t.key) return this.add.image(x, y, t.key, t.frame).setDisplaySize(R * 2, R * 2).setDepth(2);
    const arc = this.add.circle(x, y, R - 1, t.tint ?? 0xffffff).setStrokeStyle(2, 0xffffff, 0.5).setDepth(2);
    return arc;
  }

  private spawnCellSprite(r: number, c: number, intro = false): void {
    const v = this.grid.get(r, c);
    if (v === EMPTY) return;
    const { x, y } = this.geom.center(r, c, this.descent);
    const spr = this.makeBubble(x, y, v);
    this.sprites.set(`${r},${c}`, spr);
    const base = spr.scaleX;
    if (intro) {
      spr.setScale(0);
      this.tweens.add({ targets: spr, scale: base, duration: 350, delay: r * 40 + c * 8, ease: "Back.easeOut" });
    }
    this.tweens.add({ targets: spr, scaleX: base * 1.035, scaleY: base * 0.97, yoyo: true, repeat: -1,
      duration: 1100 + ((r * 7 + c * 13) % 9) * 90, delay: 400 + ((r + c) % 5) * 150, ease: "Sine.easeInOut" });
  }

  // ------------------------------------------------------------------ shots
  private hookCtx(): HookContext {
    return {
      level: this.levelIndex, score: this.score.score, combo: this.score.combo, shotsFired: this.shotsFired,
      bubblesRemaining: this.grid ? this.grid.countColored() : 0, random: this.rand,
    };
  }

  private callHook<T>(name: keyof BubblePopHooks, fallback: T, ...args: unknown[]): T {
    const fn = this.hooks?.[name] as ((...a: unknown[]) => T) | undefined;
    if (typeof fn !== "function") return fallback;
    try {
      const v = fn.apply(this.hooks, args);
      if (typeof fallback === "number" && (typeof v !== "number" || !Number.isFinite(v))) return fallback;
      return v === undefined ? fallback : v;
    } catch (err) {
      const msg = `${String(name)}: ${(err as Error)?.message ?? err}`;
      this.s.bridge.state.hookErrors.push(msg);
      console.error("[gameforge hooks]", msg);
      return fallback;
    }
  }

  private unlockedPowerUps(): PowerUpDesign[] {
    if (this.levelIndex === 0) return [];
    return this.s.config.mechanics.power_ups.filter((p) => this.levelIndex + 1 >= p.unlock_level);
  }

  private rollShot(): Shot {
    for (const pu of this.unlockedPowerUps()) {
      if (this.rand() < pu.spawn_chance) return { color: -1, kind: pu.id };
    }
    const avail = this.grid.colorsPresent();
    const pool = avail.length ? avail : this.level.colors;
    const suggested = pool[Math.floor(this.rand() * pool.length)] ?? 0;
    let color = this.callHook("pickNextColor", suggested, this.hookCtx(), pool, suggested);
    if (!pool.includes(color)) color = suggested;
    return { color, kind: "normal" };
  }

  private refreshColors(): void {
    const avail = this.grid.colorsPresent();
    if (!avail.length) return;
    for (const key of ["current", "next"] as const) {
      const sh = this[key];
      if (sh.kind === "normal" && !avail.includes(sh.color)) this[key] = { color: avail[Math.floor(this.rand() * avail.length)], kind: "normal" };
    }
  }

  private refreshShotsDisplay(): void {
    this.currentObj?.destroy();
    this.nextObj?.destroy();
    this.currentObj = this.makeBubble(SHOOTER_X, SHOOTER_Y, this.current).setDepth(6);
    this.nextObj = this.makeBubble(150, 990, this.next).setDepth(6).setScale(this.nextObjScale());
    this.syncBridge();
  }

  private nextObjScale(): number {
    const tex = this.textureFor(this.next);
    if (!tex.key) return 0.8;
    const src = this.textures.get(tex.key).getSourceImage() as HTMLImageElement;
    const fw = tex.key === "bubbles" ? this.s.config.assets.spritesheets[0]?.frameWidth ?? 128 : src.width;
    return ((this.geom.radius * 2) / fw) * 0.8;
  }

  private swap(): void {
    if (this.busy || this.paused || this.ended || !this.s.config.mechanics.swap_enabled) return;
    [this.current, this.next] = [this.next, this.current];
    this.s.audio.click();
    this.refreshShotsDisplay();
  }

  private shotParams(): PhysicsParams {
    const m = this.s.config.mechanics;
    return { geometry: this.geom, descent: this.descent, snapTolerance: m.snap_tolerance, maxRows: this.grid.maxRows };
  }

  private clampAngle(a: number): number {
    const min = (this.s.config.mechanics.min_aim_angle_deg * Math.PI) / 180;
    if (a > 0) a = a > Math.PI / 2 ? -Math.PI + min : -min; // pointer below the shooter
    return Phaser.Math.Clamp(a, -Math.PI + min, -min);
  }

  private aimAt(x: number, y: number): void {
    if (this.paused || this.ended) return;
    this.aimAngle = this.clampAngle(Math.atan2(y - SHOOTER_Y, x - SHOOTER_X));
    this.drawAim();
  }

  private drawAim(): void {
    this.aimGfx.clear();
    if (this.shooter instanceof Phaser.GameObjects.Container || this.shooter instanceof Phaser.GameObjects.Image)
      this.shooter.setRotation(this.aimAngle + Math.PI / 2);
    if (this.busy || this.paused || this.ended) return;
    const tr = traceShot(this.grid, this.shotParams(), SHOOTER_X, SHOOTER_Y, this.aimAngle, this.current.kind);
    const segs = this.s.config.mechanics.aim_guide_segments;
    let dist = 0;
    const spacing = 26;
    let n = 0;
    const color = this.current.kind === "normal"
      ? hexNum(this.s.config.art.palette.bubble_colors[this.current.color] ?? "#ffffff") : 0xffffff;
    for (let i = 1; i < tr.path.length && n < segs; i++) {
      const a = tr.path[i - 1];
      const b = tr.path[i];
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      while (dist < len && n < segs) {
        const t = dist / len;
        this.aimGfx.fillStyle(color, 0.9 - n / (segs * 1.4));
        this.aimGfx.fillCircle(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, 5 - n * 0.12);
        dist += spacing;
        n++;
      }
      dist -= len;
    }
  }

  private fire(): void {
    if (this.busy || this.paused || this.ended) return;
    const shot = this.current;
    const tr = traceShot(this.grid, this.shotParams(), SHOOTER_X, SHOOTER_Y, this.aimAngle, shot.kind);
    this.busy = true;
    this.shotsFired++;
    this.shotsSinceDescent++;
    this.s.audio.shoot();
    this.aimGfx.clear();
    this.currentObj?.destroy();
    this.currentObj = undefined;
    const obj = this.makeBubble(SHOOTER_X, SHOOTER_Y, shot).setDepth(7);
    if (this.shooter) this.tweens.add({ targets: this.shooter, y: this.shooter.y + 10, yoyo: true, duration: 60 });
    this.current = this.next;
    this.next = this.rollShot();
    this.nextObj?.destroy();
    this.nextObj = this.makeBubble(150, 990, this.next).setDepth(6).setScale(this.nextObjScale());
    this.syncBridge();
    this.projectile = { obj, path: tr.path, seg: 1, t: 0, onDone: () => this.land(shot, tr.landing, tr.burned, obj) };
  }

  update(_time: number, deltaMs: number): void {
    if (this.paused || !this.projectile) return;
    const speed = this.s.config.mechanics.shooter_speed * this.timeScale;
    let move = (speed * deltaMs) / 1000;
    const pr = this.projectile;
    while (move > 0 && pr.seg < pr.path.length) {
      const a = pr.path[pr.seg - 1];
      const b = pr.path[pr.seg];
      const len = Math.hypot(b.x - a.x, b.y - a.y) || 0.0001;
      const remain = len * (1 - pr.t);
      if (move >= remain) {
        move -= remain;
        pr.seg++;
        pr.t = 0;
        if (pr.seg < pr.path.length) this.s.audio.bounce();
      } else {
        pr.t += move / len;
        move = 0;
      }
    }
    if (pr.seg >= pr.path.length) {
      const end = pr.path[pr.path.length - 1];
      pr.obj.setPosition(end.x, end.y);
      this.projectile = null;
      pr.onDone();
      return;
    }
    const a = pr.path[pr.seg - 1];
    const b = pr.path[pr.seg];
    pr.obj.setPosition(a.x + (b.x - a.x) * pr.t, a.y + (b.y - a.y) * pr.t);
  }

  private land(shot: Shot, landing: Cell | null, burned: Cell[], obj: Phaser.GameObjects.Image | Phaser.GameObjects.Arc): void {
    const m = this.s.config.mechanics;
    const res = resolveShot(this.grid, landing, shot.color, shot.kind, m.min_cluster, burned);
    if (res.placed) {
      const { x, y } = this.geom.center(res.placed.r, res.placed.c, this.descent);
      obj.destroy();
      if (this.grid.get(res.placed.r, res.placed.c) !== EMPTY) {
        this.spawnCellSprite(res.placed.r, res.placed.c);
        this.s.audio.land();
      } else {
        // placed then immediately popped: show a transient sprite so the pop animates
        const tmp = this.makeBubble(x, y, res.color);
        this.sprites.set(`${res.placed.r},${res.placed.c}`, tmp);
      }
    } else {
      obj.destroy();
      if (shot.kind !== "normal") this.s.audio.powerUp();
      if (landing && shot.kind !== "fireball") {
        const { x, y } = this.geom.center(landing.r, landing.c, this.descent);
        this.cameras.main.shake(140, 0.006);
        this.burst(x, y, 0xffffff, 24);
      }
    }
    let delay = 0;
    res.popped.forEach((cell, i) => {
      delay = i * 30;
      this.popSprite(cell, delay);
    });
    res.dropped.forEach((cell) => this.dropSprite(cell));
    const base = this.score.scoreShot(res.popped.length, res.dropped.length);
    if (base > 0) {
      const pts = this.callHook("scoreForPop", base, this.hookCtx(), {
        popped: res.popped.length, dropped: res.dropped.length, color: shot.kind === "normal" ? res.color : -1,
        basePoints: base, powerUp: shot.kind === "normal" ? "none" : shot.kind,
      });
      this.score.add(Math.max(0, pts));
      const c = res.popped[0] ?? res.dropped[0];
      const pos = c ? this.geom.center(c.r, c.c, this.descent) : { x: GAME_WIDTH / 2, y: 400 };
      floatingText(this, this.s.config, pos.x, pos.y, `+${Math.round(pts)}`, this.s.config.art.palette.accent);
      this.s.audio.pop(res.popped.length, this.score.combo);
      if (res.dropped.length) this.s.audio.drop();
    }
    this.time.delayedCall(Math.min(500, delay + 260), () => this.afterShot());
  }

  private afterShot(): void {
    if (this.ended) return;
    this.refreshColors();
    if (this.grid.countColored() === 0) return this.winLevel();
    const interval = this.level.descent_interval;
    if (this.shotsSinceDescent >= interval) {
      this.shotsSinceDescent = 0;
      this.lowerCeiling();
    }
    if (this.checkDanger()) return;
    if (this.level.shot_limit > 0 && this.shotsFired >= this.level.shot_limit) return this.loseLife("Out of shots!");
    this.busy = false;
    this.refreshShotsDisplay();
    this.updateHud();
    this.drawAim();
  }

  private lowerCeiling(): void {
    this.descent++;
    const dy = this.geom.rowHeight;
    this.cameras.main.shake(180, 0.004);
    this.tweens.add({ targets: [...this.sprites.values()], y: `+=${dy}`, duration: 280, ease: "Cubic.easeOut" });
    this.tweens.add({ targets: this.ceiling, height: GRID_TOP + this.descent * dy, duration: 280 });
    const edge = this.children.getByName("ceilingEdge") as Phaser.GameObjects.Rectangle;
    if (edge) this.tweens.add({ targets: edge, y: GRID_TOP + this.descent * dy, duration: 280 });
  }

  private checkDanger(): boolean {
    const lowest = this.grid.lowestOccupiedRow();
    if (lowest < 0) return false;
    const y = this.geom.center(lowest, 0, this.descent).y + this.geom.radius;
    if (y >= this.dangerY) {
      this.loseLife("The bubbles reached the line!");
      return true;
    }
    return false;
  }

  private popSprite(cell: Cell, delay: number): void {
    const key = `${cell.r},${cell.c}`;
    const spr = this.sprites.get(key);
    this.sprites.delete(key);
    if (!spr) return;
    this.tweens.killTweensOf(spr);
    const tint = (spr as any).fillColor ?? 0xffffff;
    this.time.delayedCall(delay, () => this.burst(spr.x, spr.y, tint, 8));
    this.tweens.add({ targets: spr, scale: spr.scaleX * 1.4, alpha: 0, duration: 220, delay, ease: "Quad.easeOut",
      onComplete: () => spr.destroy() });
  }

  private dropSprite(cell: Cell): void {
    const key = `${cell.r},${cell.c}`;
    const spr = this.sprites.get(key);
    this.sprites.delete(key);
    if (!spr) return;
    this.tweens.killTweensOf(spr);
    this.tweens.add({ targets: spr, y: GAME_HEIGHT + 80, x: spr.x + Phaser.Math.Between(-40, 40), angle: Phaser.Math.Between(-90, 90),
      duration: 650 + Phaser.Math.Between(0, 200), ease: "Quad.easeIn", onComplete: () => spr.destroy() });
  }

  private burst(x: number, y: number, tint: number, count: number): void {
    const e = this.add.particles(x, y, "particle", {
      lifespan: 480, speed: { min: 80, max: 280 }, scale: { start: 0.7, end: 0 }, alpha: { start: 1, end: 0 },
      tint, emitting: false,
    });
    e.setDepth(20);
    e.explode(count);
    this.time.delayedCall(700, () => e.destroy());
  }

  // ------------------------------------------------------------------ level flow
  private winLevel(): void {
    this.ended = true;
    this.busy = true;
    for (const cell of this.grid.occupied()) {
      this.grid.set(cell.r, cell.c, EMPTY);
      this.dropSprite(cell); // leftover stones fall
    }
    const extra = this.callHook("levelClearBonus", 0, this.hookCtx(), this.shotsFired);
    const bonus = this.score.levelClearBonus(this.shotsFired, this.level.shot_limit) + Math.max(0, extra);
    this.score.add(bonus);
    const levelScore = this.score.score - this.levelStartScore;
    const stars = this.score.stars(levelScore, this.level.star_thresholds);
    this.s.save.recordLevel(this.levelIndex, this.score.score, stars);
    this.updateHud();
    this.s.audio.levelUp();
    const last = this.levelIndex >= this.s.levels.length - 1;
    this.s.bridge.set({ status: "level_complete", isBusy: true });
    this.syncBridge();
    const { config, bridge } = this.s;
    const panel = this.add.container(GAME_WIDTH / 2, GAME_HEIGHT / 2).setDepth(40);
    const bg = this.add.rectangle(0, 0, 560, 440, hexNum(config.art.palette.ui_panel), 0.95).setStrokeStyle(4, 0xffffff, 0.5);
    const head = this.add.text(0, -150, last ? "FINAL LEVEL CLEAR!" : "LEVEL CLEAR!", textStyle(config, 46, config.art.palette.accent)).setOrigin(0.5);
    const st = this.add.text(0, -70, "★".repeat(stars) + "☆".repeat(3 - stars), textStyle(config, 64, "#ffd166")).setOrigin(0.5);
    const sc = this.add.text(0, 10, `Bonus +${bonus}   Score ${this.score.score}`, textStyle(config, 26)).setOrigin(0.5);
    panel.add([bg, head, st, sc]);
    panel.setScale(0.3);
    this.tweens.add({ targets: panel, scale: 1, duration: 400, ease: "Back.easeOut" });
    const go = () => {
      if (!this.scene.isActive()) return;
      if (last) this.scene.start("result", { victory: true, score: this.score.score, level: this.levelIndex });
      else this.scene.restart({ level: this.levelIndex + 1, score: this.score.score, lives: this.lives.current, fresh: false });
    };
    const btn = makeButton(this, config, bridge, "next", GAME_WIDTH / 2, GAME_HEIGHT / 2 + 120, last ? "FINISH" : "NEXT LEVEL", go);
    btn.setDepth(41);
    this.time.delayedCall(2600, go);
  }

  private loseLife(reason: string): void {
    this.ended = true;
    this.busy = true;
    const alive = this.lives.lose();
    this.updateHud();
    this.s.audio.lose();
    this.cameras.main.shake(300, 0.01);
    this.showBanner(alive ? "Life lost" : "Out of lives", reason);
    this.syncBridge();
    this.time.delayedCall(1400, () => {
      if (!this.scene.isActive()) return;
      if (alive) this.scene.restart({ level: this.levelIndex, score: this.levelStartScore, lives: this.lives.current, fresh: false });
      else this.scene.start("result", { victory: false, score: this.score.score, level: this.levelIndex });
    });
  }

  private togglePause(): void {
    if (this.ended) return;
    const { config, bridge } = this.s;
    this.paused = !this.paused;
    if (this.paused) {
      this.tweens.pauseAll();
      this.time.paused = true;
      this.aimGfx.clear();
      const shade = this.add.rectangle(0, 0, GAME_WIDTH, GAME_HEIGHT, 0x000000, 0.6).setOrigin(0).setInteractive();
      const title = this.add.text(GAME_WIDTH / 2, 330, "PAUSED", textStyle(config, 64)).setOrigin(0.5);
      const resume = makeButton(this, config, bridge, "resume", GAME_WIDTH / 2, 500, "RESUME", () => this.togglePause());
      const restart = makeButton(this, config, bridge, "restart", GAME_WIDTH / 2, 610, "RESTART LEVEL", () => {
        this.scene.restart({ level: this.levelIndex, score: this.levelStartScore, lives: this.lives.current, fresh: false });
      }, { secondary: true });
      const menu = makeButton(this, config, bridge, "quit", GAME_WIDTH / 2, 720, "MENU", () => this.scene.start("menu"),
        { secondary: true, w: 220 });
      this.pauseLayer = this.add.container(0, 0, [shade, title, resume, restart, menu]).setDepth(60);
    } else {
      this.pauseLayer?.destroy(true);
      this.pauseLayer = undefined;
      this.tweens.resumeAll();
      this.time.paused = false;
      this.drawAim();
    }
    bridge.set({ isPaused: this.paused });
  }

  private showBanner(title: string, sub: string, extra?: string): void {
    const { config } = this.s;
    const t = this.add.text(GAME_WIDTH / 2, 470, title, textStyle(config, 56)).setOrigin(0.5).setDepth(30).setAlpha(0);
    const s2 = this.add.text(GAME_WIDTH / 2, 535, sub, textStyle(config, 28, config.art.palette.accent)).setOrigin(0.5).setDepth(30).setAlpha(0);
    const objs: Phaser.GameObjects.Text[] = [t, s2];
    if (extra) objs.push(this.add.text(GAME_WIDTH / 2, 585, extra, textStyle(config, 22)).setOrigin(0.5).setDepth(30).setAlpha(0));
    this.tweens.add({ targets: objs, alpha: 1, duration: 250, yoyo: true, hold: 1100, onComplete: () => objs.forEach((o) => o.destroy()) });
  }

  private updateHud(): void {
    this.scoreText.setText(`${this.score.score}`);
    this.livesText.setText("♥".repeat(this.lives.current) + "♡".repeat(Math.max(0, this.lives.max - this.lives.current)));
    const toDrop = this.level.descent_interval - this.shotsSinceDescent;
    const shots = this.level.shot_limit > 0 ? ` · ${this.level.shot_limit - this.shotsFired} shots` : "";
    this.infoText.setText(`ceiling in ${toDrop}${shots}`);
    this.comboText.setText(this.score.combo > 1 ? `combo x${this.score.multiplier().toFixed(2)}` : "");
    this.syncBridge();
  }

  // ------------------------------------------------------------------ QA bridge
  private syncBridge(): void {
    if (!this.grid) return;
    const name = (s: Shot | undefined) => (!s ? "" : s.kind !== "normal" ? s.kind : this.s.config.art.palette.bubble_color_names[s.color] ?? String(s.color));
    this.s.bridge.set({
      levelIndex: this.levelIndex, score: this.score.score, lives: this.lives.current, shotsFired: this.shotsFired,
      bubblesRemaining: this.grid.countColored(), floatingCount: this.grid.floating().length,
      popsTotal: this.score.popsTotal, dropsTotal: this.score.dropsTotal, combo: this.score.combo,
      isBusy: this.busy, isPaused: this.paused, currentBubble: name(this.current), nextBubble: name(this.next),
      descent: this.descent,
    });
  }

  private registerBridge(): void {
    const b = this.s.bridge;
    const aimClient = (angle: number) => {
      const d = 260;
      return b.gameToClient(SHOOTER_X + Math.cos(angle) * d, SHOOTER_Y + Math.sin(angle) * d);
    };
    b.register("planShot", () => {
      const m = this.s.config.mechanics;
      const plan = planBestShot(this.grid, this.shotParams(), SHOOTER_X, SHOOTER_Y, this.current.color, this.current.kind,
        m.min_cluster, m.min_aim_angle_deg + 0.5);
      return { angleDeg: (plan.angle * 180) / Math.PI, pops: plan.pops, drops: plan.drops, aim: aimClient(plan.angle) };
    });
    b.register("aimPoint", (angleDeg: number) => aimClient(this.clampAngle((angleDeg * Math.PI) / 180)));
    b.register("startLevel", (i: number) => {
      const mgr = this.game.scene;
      for (const k of ["menu", "result"]) if (mgr.isActive(k)) mgr.stop(k);
      mgr.start("play", { level: i, fresh: true });
    });
    b.register("setLives", (n: number) => {
      this.lives.current = n;
      this.updateHud();
    });
    b.register("setTimeScale", (s: number) => {
      this.timeScale = s;
      this.tweens.timeScale = s;
      this.time.timeScale = s;
    });
    b.register("levelInfo", () => ({
      index: this.levelIndex,
      expectedBubbles: HexGrid.fromStrings(this.level.grid, this.level.cols, this.grid.maxRows).countColored(),
      renderedSprites: this.sprites.size,
      occupied: this.grid.occupied().length,
      floating: this.grid.floating().length,
      name: this.level.name,
    }));
    b.register("debugClearBoard", () => {
      for (const cell of this.grid.occupied()) {
        if (this.grid.get(cell.r, cell.c) !== STONE) {
          this.grid.set(cell.r, cell.c, EMPTY);
          this.popSprite(cell, 0);
        }
      }
      this.syncBridge();
      this.time.delayedCall(50, () => this.afterShot());
    });
  }
}
