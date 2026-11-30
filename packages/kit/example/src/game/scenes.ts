import Phaser from "phaser";
import * as kit from "@kit";
import { CONTROLS, LEVELS, TITLE } from "./config";

export class BootScene extends Phaser.Scene {
  constructor() {
    super("boot");
  }
  preload(): void {
    kit.preloadAssets(this);
  }
  create(): void {
    this.scene.start("menu");
  }
}

export class MenuScene extends Phaser.Scene {
  constructor() {
    super("menu");
  }
  create(): void {
    kit.setStatus("menu", "menu");
    kit.report({ score: 0, level: 1, lives: 3, progress: 0, player: null });
    const { width, height } = this.scale;
    this.add.image(width / 2, height / 2, "background").setDisplaySize(width, height);
    kit.label(this, width / 2, height * 0.3, TITLE, 72, "#ffe066");
    CONTROLS.instructions.forEach((line, i) => kit.label(this, width / 2, height * 0.45 + i * 44, line, 26));
    const start = () => this.scene.start("play", { level: 0, score: 0, lives: 3 });
    kit.button(this, width / 2, height * 0.7, "Play", start, { id: "start" });
    this.input.keyboard?.once("keydown-ENTER", start);
    this.input.keyboard?.once("keydown-SPACE", start);
  }
}

type PlayData = { level: number; score: number; lives: number };

export class PlayScene extends Phaser.Scene {
  private player!: Phaser.Physics.Arcade.Image;
  private falling!: Phaser.Physics.Arcade.Group;
  private keys!: Record<"left" | "right" | "a" | "d", Phaser.Input.Keyboard.Key>;
  private hud!: Phaser.GameObjects.Text;
  private data0: PlayData = { level: 0, score: 0, lives: 3 };
  private caught = 0;
  private paused = false;
  private ended = false;
  private pauseUi: Phaser.GameObjects.GameObject[] = [];
  private spawnTimer?: Phaser.Time.TimerEvent;

  constructor() {
    super("play");
  }

  init(data: PlayData): void {
    this.data0 = { ...data };
    this.caught = 0;
    this.paused = false;
    this.ended = false;
    this.pauseUi = [];
  }

  create(): void {
    const { width, height } = this.scale;
    const lvl = LEVELS[this.data0.level];
    this.add.image(width / 2, height / 2, "background").setDisplaySize(width, height);
    this.player = this.physics.add.image(width / 2, height - 120, "player").setDisplaySize(120, 120);
    this.player.setCollideWorldBounds(true);
    this.falling = this.physics.add.group();
    const kb = this.input.keyboard!;
    this.keys = {
      left: kb.addKey("LEFT"), right: kb.addKey("RIGHT"), a: kb.addKey("A"), d: kb.addKey("D"),
    };
    kb.on("keydown-P", () => this.togglePause());
    kb.on("keydown-ESC", () => this.togglePause());
    this.input.on("pointermove", (p: Phaser.Input.Pointer) => {
      if (p.isDown && !this.paused) this.player.x = Phaser.Math.Clamp(p.x, 60, width - 60);
    });
    this.hud = kit.label(this, 20, 40, "", 30, "#ffffff", 0);
    this.spawnTimer = this.time.addEvent({ delay: lvl.spawnMs, loop: true, callback: () => this.spawn() });
    this.physics.add.overlap(this.player, this.falling, (_p, obj) => this.collect(obj as Phaser.Physics.Arcade.Image));
    kit.onDebug("debugWin", () => this.completeLevel());
    kit.onDebug("debugLose", () => this.gameOver());
    kit.setStatus("playing", "play");
    this.sync();
  }

  private spawn(): void {
    if (this.paused || this.ended) return;
    const lvl = LEVELS[this.data0.level];
    const isRock = Math.random() < lvl.rockChance;
    const o = this.falling.create(Phaser.Math.Between(60, this.scale.width - 60), -40, isRock ? "rock" : "star") as
      Phaser.Physics.Arcade.Image;
    o.setDisplaySize(isRock ? 90 : 70, isRock ? 90 : 70).setData("rock", isRock);
    o.setVelocityY(lvl.speed + Phaser.Math.Between(0, 80));
  }

  private collect(o: Phaser.Physics.Arcade.Image): void {
    if (this.ended) return;
    const rock = o.getData("rock") as boolean;
    o.destroy();
    if (rock) {
      kit.sfx("hurt");
      this.cameras.main.shake(200, 0.01);
      this.data0.lives -= 1;
      if (this.data0.lives <= 0) return this.gameOver();
    } else {
      kit.sfx("coin");
      this.caught += 1;
      this.data0.score += 10 * (this.data0.level + 1);
      if (this.caught >= LEVELS[this.data0.level].target) return this.completeLevel();
    }
    this.sync();
  }

  private sync(): void {
    const lvl = LEVELS[this.data0.level];
    this.hud.setText(`Score ${this.data0.score}   Lives ${this.data0.lives}   ${lvl.name} ${this.caught}/${lvl.target}`);
    kit.report({ score: this.data0.score, level: this.data0.level + 1, lives: this.data0.lives,
                 progress: this.caught, player: { x: this.player.x, y: this.player.y } });
  }

  update(): void {
    if (this.paused || this.ended) return;
    const left = this.keys.left.isDown || this.keys.a.isDown;
    const right = this.keys.right.isDown || this.keys.d.isDown;
    this.player.setVelocityX(left ? -520 : right ? 520 : 0);
    this.falling.getChildren().forEach((c) => {
      const o = c as Phaser.Physics.Arcade.Image;
      if (o.y > this.scale.height + 60) o.destroy();
    });
    kit.report({ player: { x: this.player.x, y: this.player.y } });
  }

  private togglePause(): void {
    if (this.ended) return;
    this.paused = !this.paused;
    if (this.paused) {
      this.physics.pause();
      this.pauseUi = [kit.overlay(this), kit.label(this, this.scale.width / 2, this.scale.height * 0.4, "Paused", 64),
        kit.button(this, this.scale.width / 2, this.scale.height * 0.55, "Resume", () => this.togglePause(), { id: "resume" })];
      kit.setStatus("paused");
    } else {
      this.physics.resume();
      this.pauseUi.forEach((o) => o.destroy());
      this.pauseUi = [];
      kit.setStatus("playing");
    }
  }

  private completeLevel(): void {
    if (this.ended) return;
    this.ended = true;
    this.spawnTimer?.remove();
    this.physics.pause();
    const last = this.data0.level >= LEVELS.length - 1;
    this.data0.score += 100;
    this.sync();
    this.scene.start("end", { ...this.data0, outcome: last ? "victory" : "level_complete" });
  }

  private gameOver(): void {
    if (this.ended) return;
    this.ended = true;
    this.spawnTimer?.remove();
    this.physics.pause();
    this.data0.lives = Math.max(0, this.data0.lives);
    this.sync();
    this.scene.start("end", { ...this.data0, outcome: "game_over" });
  }
}

type EndData = PlayData & { outcome: "level_complete" | "victory" | "game_over" };

export class EndScene extends Phaser.Scene {
  constructor() {
    super("end");
  }
  create(data: EndData): void {
    const { width, height } = this.scale;
    this.add.image(width / 2, height / 2, "background").setDisplaySize(width, height);
    kit.overlay(this, 0.45);
    const titles = { level_complete: "Level Complete!", victory: "You Win!", game_over: "Game Over" };
    kit.label(this, width / 2, height * 0.35, titles[data.outcome], 72, data.outcome === "game_over" ? "#ff6b6b" : "#ffe066");
    kit.label(this, width / 2, height * 0.47, `Score ${data.score}`, 40);
    kit.setStatus(data.outcome, "end");
    kit.sfx(data.outcome === "game_over" ? "lose" : data.outcome === "victory" ? "win" : "levelup");
    if (data.outcome === "level_complete") {
      const next = () => this.scene.start("play", { level: data.level + 1, score: data.score, lives: data.lives });
      kit.button(this, width / 2, height * 0.62, "Next Level", next, { id: "next" });
      this.input.keyboard?.once("keydown-ENTER", next);
    } else {
      const again = () => this.scene.start("play", { level: 0, score: 0, lives: 3 });
      kit.button(this, width / 2, height * 0.62, "Play Again", again, { id: "restart" });
      kit.button(this, width / 2, height * 0.74, "Menu", () => this.scene.start("menu"), { id: "menu" });
      this.input.keyboard?.once("keydown-ENTER", again);
    }
  }
}
