// GameForge QA playtest - runs inside the isolated sandbox container.
// Usage: node playtest.mjs <distDir> <outDir>
// Serves the production build, launches headless Chromium, and plays the game through real
// pointer/keyboard input. The TestBridge (window.__GAMEFORGE__) is used to read state, locate
// buttons and plan shots; explicit debug controls are recorded in the report.
import { chromium } from "playwright";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";

const [, , distDir = "dist", outDir = "qa-out"] = process.argv;
const shotsDir = path.join(outDir, "screenshots");
fs.mkdirSync(path.join(shotsDir, "levels"), { recursive: true });

const MIME = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".png": "image/png",
  ".jpg": "image/jpeg", ".json": "application/json", ".svg": "image/svg+xml", ".webp": "image/webp" };

const server = http.createServer((req, res) => {
  const url = decodeURIComponent((req.url || "/").split("?")[0]);
  let file = path.join(distDir, url === "/" ? "index.html" : url);
  if (!path.resolve(file).startsWith(path.resolve(distDir))) { res.writeHead(403); return res.end(); }
  fs.readFile(file, (err, data) => {
    if (err) { res.writeHead(404); return res.end("not found"); }
    res.writeHead(200, { "Content-Type": MIME[path.extname(file)] || "application/octet-stream" });
    res.end(data);
  });
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}/index.html?renderer=canvas&mute&offline`;

const checks = [];
const screenshots = [];
const consoleErrors = [];
const failedRequests = [];
const metrics = {};
const t0 = Date.now();

function record(id, status, details, extra = {}) {
  checks.push({ id, status, details, ...extra });
  console.log(`[${status.toUpperCase()}] ${id}: ${details}`);
}

const browser = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"] });
const page = await browser.newPage({ viewport: { width: 720, height: 1080 } });
page.on("console", (m) => {
  if (m.type() === "error" && !/net::ERR_|fonts\.(googleapis|gstatic)/.test(m.text())) consoleErrors.push(m.text().slice(0, 500));
});
page.on("pageerror", (e) => consoleErrors.push(`pageerror: ${String(e?.stack || e).slice(0, 800)}`));
page.on("requestfailed", (r) => { if (r.url().startsWith("http://127.0.0.1")) failedRequests.push(r.url()); });

const st = () => page.evaluate(() => window.__GAMEFORGE__?.getState?.() ?? null);
const call = (name, ...args) => page.evaluate(([n, a]) => window.__GAMEFORGE__.call(n, ...a), [name, args]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitFor(pred, timeout = 15000, interval = 100) {
  const end = Date.now() + timeout;
  let s = null;
  while (Date.now() < end) {
    s = await st().catch(() => null);
    if (s && pred(s)) return s;
    await sleep(interval);
  }
  return null;
}

async function shot(name) {
  const file = path.join(shotsDir, `${name}.png`);
  await page.screenshot({ path: file });
  screenshots.push(`screenshots/${name}.png`);
}

async function clickButton(id) {
  const pt = await page.evaluate((i) => window.__GAMEFORGE__.buttonCenter(i), id);
  if (!pt) return false;
  await page.mouse.move(pt.x, pt.y);
  await page.mouse.down();
  await page.mouse.up();
  return true;
}

async function fireAt(pt) {
  const before = await st();
  await page.mouse.move(pt.x, pt.y, { steps: 2 });
  await page.mouse.down();
  await page.mouse.up();
  const fired = await waitFor((s) => s.shotsFired > before.shotsFired || s.status !== "playing", 3000, 30);
  if (!fired) return { fired: false };
  const settled = await waitFor((s) => !s.isBusy || s.status !== "playing", 8000, 40);
  return { fired: true, state: settled };
}

async function playLevel(maxShots = 160) {
  let s = await st();
  const startLevel = s.levelIndex;
  for (let i = 0; i < maxShots; i++) {
    s = await st();
    if (s.status !== "playing" || s.levelIndex !== startLevel) break;
    if (s.isBusy) { await waitFor((x) => !x.isBusy || x.status !== "playing", 8000, 40); continue; }
    const plan = await call("planShot");
    await fireAt(plan.aim);
  }
  return waitFor((x) => x.status !== "playing" || x.levelIndex !== startLevel, 4000);
}

let fatal = null;
try {
  // ---------------------------------------------------------------- boot
  await page.goto(base, { waitUntil: "load", timeout: 30000 });
  const booted = await waitFor((s) => s.status === "menu", 20000);
  if (!booted) throw new Error(`game did not reach the menu (state: ${JSON.stringify(await st())})`);
  record("boot", "pass", `reached menu in ${Date.now() - t0}ms`);
  await sleep(400);
  await shot("01-menu");

  const assets = booted.assets;
  if (assets.missing.length || failedRequests.length)
    record("assets_loaded", "fail", `missing assets: ${[...assets.missing, ...failedRequests].join(", ")}`, { missing: assets.missing });
  else record("assets_loaded", "pass", `${assets.loaded.length} assets loaded`);

  // ---------------------------------------------------------------- menu -> play (real click)
  const clicked = await clickButton("play");
  const playing = clicked && (await waitFor((s) => s.status === "playing" && s.levelIndex === 0, 8000));
  record("menu_start", playing ? "pass" : "fail", playing ? "PLAY button starts level 1" : "clicking PLAY did not start the game");
  if (!playing) throw new Error("cannot start game from menu");
  await sleep(1700); // level banner
  await shot("02-level1-start");

  // ---------------------------------------------------------------- input fires
  const s0 = await st();
  const aim = await call("aimPoint", -100);
  const r1 = await fireAt(aim);
  const s1 = await st();
  record("input_fires", r1.fired && s1.shotsFired === s0.shotsFired + 1 ? "pass" : "fail",
    r1.fired ? `pointer release fired a bubble (shots ${s0.shotsFired}→${s1.shotsFired})` : "pointer input did not fire");

  // ---------------------------------------------------------------- play level 1 with the bot
  await call("setTimeScale", 2.5);
  const lvlStart = Date.now();
  let midShot = false;
  let scoreAfterFirstPop = null;
  for (let i = 0; i < 160; i++) {
    const s = await st();
    if (s.status !== "playing" || s.levelIndex !== 0) break;
    const plan = await call("planShot");
    const before = s.popsTotal;
    await fireAt(plan.aim);
    const after = await st();
    if (scoreAfterFirstPop === null && after.popsTotal > before) scoreAfterFirstPop = { pops: after.popsTotal, score: after.score };
    if (!midShot && i >= 3) { await shot("03-level1-midplay"); midShot = true; }
  }
  const sp = await st();
  record("cluster_pop", sp.popsTotal > 0 ? "pass" : "fail", `${sp.popsTotal} bubbles popped, ${sp.dropsTotal} dropped`);
  record("score_increases", scoreAfterFirstPop && scoreAfterFirstPop.score > 0 ? "pass" : "fail",
    scoreAfterFirstPop ? `score ${scoreAfterFirstPop.score} after first pop` : "score never increased");
  const done = await waitFor((s) => s.status === "level_complete" || (s.status === "playing" && s.levelIndex === 1), 6000);
  metrics.level1_seconds = (Date.now() - lvlStart) / 1000;
  if (done) {
    record("level_complete", "pass", `level 1 cleared by playing in ${metrics.level1_seconds.toFixed(1)}s (${sp.shotsFired} shots)`, { level_index: 0 });
    await shot("04-level-complete");
  } else {
    record("level_complete", "fail", `bot could not clear level 1 (state ${JSON.stringify({ status: sp.status, remaining: sp.bubblesRemaining, lives: sp.lives })})`, { level_index: 0 });
  }

  // ---------------------------------------------------------------- level transition
  const next = await waitFor((s) => s.status === "playing" && s.levelIndex === 1, 8000);
  record("level_transition", next ? "pass" : "fail", next ? "advanced to level 2 automatically" : "did not advance to level 2", { level_index: 1 });
  if (next) { await sleep(1700); await shot("05-level2"); }

  // ---------------------------------------------------------------- pause / resume (keyboard)
  await waitFor((s) => !s.isBusy, 4000);
  await page.keyboard.press("p");
  const paused = await waitFor((s) => s.isPaused, 2000);
  if (paused) await shot("06-paused");
  await page.keyboard.press("p");
  const resumed = await waitFor((s) => !s.isPaused, 2000);
  record("pause_resume", paused && resumed ? "pass" : "fail", paused && resumed ? "P pauses and resumes" : "pause toggle failed");

  // ---------------------------------------------------------------- bot-clear a sample of further levels
  const levelCount = (await st()).levelCount;
  metrics.level_count = levelCount;
  const sample = [1, 2].filter((i) => i < levelCount);
  const botResults = [];
  for (const li of sample) {
    await call("startLevel", li);
    await waitFor((s) => s.status === "playing" && s.levelIndex === li && !s.isBusy, 6000);
    await call("setLives", 99);
    await call("setTimeScale", 3);
    const res = await playLevel(220);
    const ok = !!res && (res.status === "level_complete" || res.levelIndex === li + 1 || res.status === "victory");
    botResults.push({ level_index: li, cleared: ok, shots: (await st()).shotsFired });
  }
  const uncleared = botResults.filter((b) => !b.cleared);
  record("bot_levels", uncleared.length ? "warn" : "pass",
    uncleared.length ? `bot could not clear level(s) ${uncleared.map((b) => b.level_index + 1).join(", ")}` :
      `bot cleared sample levels ${sample.map((i) => i + 1).join(", ")}`, { results: botResults });

  // ---------------------------------------------------------------- every level loads and renders
  const levelProblems = [];
  for (let li = 0; li < levelCount; li++) {
    await call("startLevel", li);
    const ok = await waitFor((s) => s.status === "playing" && s.levelIndex === li, 6000);
    await sleep(500);
    const info = ok ? await call("levelInfo") : null;
    if (!info) levelProblems.push({ level_index: li, problem: "did not load" });
    else {
      if (info.floating > 0) levelProblems.push({ level_index: li, problem: `${info.floating} floating bubble(s) in layout` });
      if (info.renderedSprites !== info.occupied) levelProblems.push({ level_index: li, problem: `rendered ${info.renderedSprites} sprites for ${info.occupied} cells` });
      if (info.expectedBubbles === 0) levelProblems.push({ level_index: li, problem: "no bubbles" });
    }
    if (li < 30) await shot(`levels/level-${String(li + 1).padStart(2, "0")}`);
  }
  record("all_levels_load", levelProblems.length ? "fail" : "pass",
    levelProblems.length ? levelProblems.map((p) => `L${p.level_index + 1}: ${p.problem}`).join("; ") : `all ${levelCount} levels load and render`,
    { problems: levelProblems });

  // ---------------------------------------------------------------- game over by playing badly
  await call("startLevel", 0);
  await waitFor((s) => s.status === "playing" && s.levelIndex === 0 && !s.isBusy, 6000);
  await call("setLives", 1);
  await call("setTimeScale", 4);
  let over = null;
  for (let i = 0; i < 200 && !over; i++) {
    const s = await st();
    if (s.status === "game_over") { over = s; break; }
    if (s.status !== "playing") { await sleep(150); continue; }
    const aimL = await call("aimPoint", i % 2 ? -150 : -30);
    await fireAt(aimL);
    over = (await st()).status === "game_over" ? await st() : null;
  }
  over = over || (await waitFor((s) => s.status === "game_over", 5000));
  record("game_over", over ? "pass" : "fail", over ? "losing the last life shows the game-over screen" : "could not reach game over");
  if (over) { await sleep(700); await shot("07-game-over"); }

  // ---------------------------------------------------------------- victory screen (debug clear of final level)
  await call("setTimeScale", 2);
  await call("startLevel", levelCount - 1);
  await waitFor((s) => s.status === "playing" && s.levelIndex === levelCount - 1 && !s.isBusy, 6000);
  await sleep(300);
  await call("debugClearBoard");
  const win = await waitFor((s) => s.status === "victory", 10000);
  record("victory", win ? "pass" : "fail", win ? "clearing the final level shows the victory screen (board cleared via debug control)" :
    "victory screen not shown after final level", { debug_control: "debugClearBoard" });
  if (win) { await sleep(800); await shot("08-victory"); }

  // ---------------------------------------------------------------- performance
  const fps = (await st()).fps;
  metrics.fps = fps;
  record("performance", fps >= 24 ? "pass" : "warn", `~${fps} fps in headless Chromium (software rendering)`);

  // ---------------------------------------------------------------- mobile viewport smoke test
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await mobile.goto(base, { waitUntil: "load" });
  await mobile.waitForFunction(() => window.__GAMEFORGE__?.state?.status === "menu", null, { timeout: 15000 }).catch(() => {});
  await mobile.waitForTimeout(400);
  await mobile.screenshot({ path: path.join(shotsDir, "09-mobile-menu.png") });
  screenshots.push("screenshots/09-mobile-menu.png");
  await mobile.close();
} catch (err) {
  fatal = String(err?.stack || err);
  record("playtest_fatal", "fail", fatal.slice(0, 1000));
  try { await shot("99-failure"); } catch {}
}

const hookErrors = (await st().catch(() => null))?.hookErrors ?? [];
record("no_console_errors", consoleErrors.length ? "fail" : "pass",
  consoleErrors.length ? `${consoleErrors.length} console error(s): ${consoleErrors.slice(0, 3).join(" | ")}` : "no console errors",
  { errors: consoleErrors.slice(0, 50), hook_errors: hookErrors });

await browser.close();
server.close();
metrics.duration_s = (Date.now() - t0) / 1000;
fs.writeFileSync(path.join(outDir, "playtest.json"), JSON.stringify({ checks, screenshots, consoleErrors, metrics, fatal }, null, 2));
console.log(`playtest finished in ${metrics.duration_s}s`);
