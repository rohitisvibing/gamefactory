// GameForge QA playtest - runs inside the isolated sandbox container.
// Usage: node playtest.mjs <distDir> <outDir>
//
// Genre-agnostic: the game declares its controls on window.__GAMEFORGE__ (keys + pointer style) and reports
// observable state (status, score, level, lives, progress, player). The bot plays with exactly those real
// keyboard / pointer inputs. The only shortcuts are explicit debug handlers (debugWin / debugLose) used to reach
// end screens; every use is recorded in the report.
import { chromium } from "playwright";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";

const [, , distDir = "dist", outDir = "qa-out"] = process.argv;
const shotsDir = path.join(outDir, "screenshots");
fs.mkdirSync(shotsDir, { recursive: true });

const MIME = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".png": "image/png",
  ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".json": "application/json", ".svg": "image/svg+xml",
  ".webp": "image/webp", ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".wav": "audio/wav" };

const server = http.createServer((req, res) => {
  const url = decodeURIComponent((req.url || "/").split("?")[0]);
  const file = path.join(distDir, url === "/" ? "index.html" : url);
  if (!path.resolve(file).startsWith(path.resolve(distDir))) { res.writeHead(403); return res.end(); }
  fs.readFile(file, (err, data) => {
    if (err) { res.writeHead(404); return res.end("not found"); }
    res.writeHead(200, { "Content-Type": MIME[path.extname(file).toLowerCase()] || "application/octet-stream" });
    res.end(data);
  });
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const URL_ = `http://127.0.0.1:${server.address().port}/index.html?renderer=canvas&mute`;

const checks = [];
const screenshots = [];
const consoleErrors = [];
const failedRequests = [];
const metrics = { debugUsed: [] };
const t0 = Date.now();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function record(id, status, details, extra = {}) {
  checks.push({ id, status, details, ...extra });
  console.log(`[${status.toUpperCase()}] ${id}: ${details}`);
}

const browser = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader",
  "--autoplay-policy=no-user-gesture-required"] });

function wire(page, sink) {
  page.on("console", (m) => {
    if (m.type() === "error" && !/net::ERR_|favicon|fonts\.(googleapis|gstatic)/.test(m.text())) sink.push(m.text().slice(0, 500));
  });
  page.on("pageerror", (e) => sink.push(`pageerror: ${String(e?.stack || e).slice(0, 900)}`));
  page.on("requestfailed", (r) => { if (r.url().startsWith("http://127.0.0.1")) failedRequests.push(r.url()); });
}

const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
wire(page, consoleErrors);

const st = (p = page) => p.evaluate(() => window.__GAMEFORGE__?.getState?.() ?? null).catch(() => null);
const bridgeInfo = (p = page) => p.evaluate(() => {
  const b = window.__GAMEFORGE__;
  return b ? { ready: b.ready, controls: b.controls, w: b.gameWidth, h: b.gameHeight, title: b.title,
    handlers: b.handlerNames?.() ?? [], buttons: Object.keys(b.buttons || {}) } : null;
}).catch(() => null);
const call = (name, ...args) => page.evaluate(([n, a]) => window.__GAMEFORGE__.call(n, ...a), [name, args]);
const hasHandler = (name) => page.evaluate((n) => !!window.__GAMEFORGE__?.has?.(n), name).catch(() => false);

async function waitFor(pred, timeout = 8000, interval = 100, p = page) {
  const end = Date.now() + timeout;
  let s = null;
  while (Date.now() < end) {
    s = await st(p);
    if (s && pred(s)) return s;
    await sleep(interval);
  }
  return null;
}

async function shot(name, p = page) {
  const file = path.join(shotsDir, `${name}.png`);
  try {
    await p.screenshot({ path: file, timeout: 15000 });
    screenshots.push(`screenshots/${name}.png`);
  } catch (e) {
    console.log(`screenshot ${name} failed: ${e}`);
  }
}

async function clickButton(id, p = page) {
  const pt = await p.evaluate((i) => window.__GAMEFORGE__?.buttonCenter(i), id).catch(() => null);
  if (!pt) return false;
  await p.mouse.move(pt.x, pt.y);
  await p.mouse.down();
  await sleep(40);
  await p.mouse.up();
  return true;
}

async function canvasBox(p = page) {
  return p.evaluate(() => {
    const c = document.querySelector("canvas");
    if (!c) return null;
    const r = c.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  }).catch(() => null);
}

/** Observable fingerprint of the game state (what input is expected to change). */
function observable(s) {
  if (!s) return "";
  return JSON.stringify({ score: s.score, level: s.level, lives: s.lives, progress: s.progress, status: s.status,
    player: s.player ? { x: Math.round(s.player.x), y: Math.round(s.player.y) } : null, custom: s.custom });
}

async function pointerAction(kind, box, rnd = Math.random) {
  const at = (fx, fy) => ({ x: box.x + box.w * fx, y: box.y + box.h * fy });
  const a = at(0.2 + rnd() * 0.6, 0.3 + rnd() * 0.5);
  if (kind === "tap") {
    await page.mouse.click(a.x, a.y);
  } else if (kind === "hold") {
    await page.mouse.move(a.x, a.y); await page.mouse.down(); await sleep(400 + rnd() * 500); await page.mouse.up();
  } else if (kind === "drag") {
    const b = at(0.1 + rnd() * 0.8, 0.3 + rnd() * 0.5);
    await page.mouse.move(a.x, a.y); await page.mouse.down();
    await page.mouse.move(b.x, b.y, { steps: 12 }); await sleep(120); await page.mouse.up();
  } else if (kind === "aim_release") {
    const b = at(0.1 + rnd() * 0.8, 0.15 + rnd() * 0.5);
    await page.mouse.move(a.x, a.y); await page.mouse.down();
    await page.mouse.move(b.x, b.y, { steps: 8 }); await sleep(150); await page.mouse.up();
  }
}

async function holdKey(key, ms) {
  await page.keyboard.down(key);
  await sleep(ms);
  await page.keyboard.up(key);
}

/** Get from any screen back into active play (via real button clicks / Enter). */
async function ensurePlaying(timeout = 8000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const s = await st();
    if (!s) { await sleep(200); continue; }
    if (s.status === "playing") return s;
    if (s.status === "paused") { await page.keyboard.press("KeyP"); await sleep(300); continue; }
    const order = s.status === "menu" ? ["start"] : s.status === "level_complete" ? ["next", "continue"]
      : ["restart", "start", "menu", "next"];
    let clicked = false;
    for (const id of order) if (await clickButton(id)) { clicked = true; break; }
    if (!clicked) await page.keyboard.press("Enter");
    await sleep(600);
  }
  return null;
}

let info = null;
try {
  // ------------------------------------------------------------------ boot
  await page.goto(URL_, { waitUntil: "load", timeout: 30000 });
  const booted = await page.waitForFunction(() => window.__GAMEFORGE__?.ready === true, null, { timeout: 20000 })
    .then(() => true).catch(() => false);
  info = await bridgeInfo();
  if (info && info.w && info.h) {
    const scale = Math.min(1, 1000 / Math.max(info.w, info.h));
    await page.setViewportSize({ width: Math.round(info.w * scale), height: Math.round(info.h * scale) });
  }
  const menuState = await waitFor((s) => s.status !== "booting", 15000);
  record("boot", booted && menuState ? "pass" : "fail",
    booted ? (menuState ? `booted to '${menuState.status}' in ${Date.now() - t0} ms` : "game stayed in 'booting'")
      : "window.__GAMEFORGE__ never became ready (game did not boot)");
  metrics.controls = info?.controls ?? null;
  metrics.resolution = info ? `${info.w}x${info.h}` : null;
  if (!booted) throw new Error("boot failed");

  // ------------------------------------------------------------------ assets
  const assetState = await waitFor((s) => (s.assets.loaded.length + s.assets.missing.length) > 0, 8000);
  const miss = assetState?.assets.missing ?? [];
  record("assets_loaded", !assetState ? "warn" : miss.length ? "fail" : "pass",
    !assetState ? "game never called preloadAssets() / reported assets"
      : miss.length ? `missing assets: ${miss.join(", ")}` : `${assetState.assets.loaded.length} assets loaded`,
    { missing: miss });

  // ------------------------------------------------------------------ menu + start
  const menu = await waitFor((s) => s.status === "menu", 6000);
  info = await bridgeInfo();
  await sleep(500);
  await shot("01-menu");
  const hasStart = (info?.buttons || []).includes("start");
  record("menu", menu && hasStart ? "pass" : "fail",
    menu ? (hasStart ? "main menu shown with a 'start' button" : "menu shown but no button with id 'start' registered")
      : `expected status 'menu' after boot, got '${(await st())?.status}'`);
  if (hasStart) await clickButton("start"); else await page.keyboard.press("Enter");
  const playing = await waitFor((s) => s.status === "playing", 6000);
  record("start_game", playing ? "pass" : "fail",
    playing ? `start ${hasStart ? "button" : "via Enter"} -> playing (level ${playing.level}/${playing.levelCount})`
      : `status stayed '${(await st())?.status}' after pressing start`);
  if (!playing && !(await ensurePlaying())) throw new Error("could not enter gameplay");
  await sleep(800);
  await shot("02-play-start");

  // ------------------------------------------------------------------ controls respond
  const controls = info?.controls || { keys: [], pointer: "none" };
  const keys = (controls.keys || []).slice(0, 8);
  const results = [];
  for (const key of keys) {
    if (!(await ensurePlaying(4000))) break;
    const before = observable(await st());
    await holdKey(key, 450);
    await sleep(150);
    const after = observable(await st());
    results.push({ input: key, changed: before !== after });
  }
  if (controls.pointer && controls.pointer !== "none") {
    for (let i = 0; i < 3; i++) {
      if (!(await ensurePlaying(4000))) break;
      const box = await canvasBox();
      const before = observable(await st());
      if (box) await pointerAction(controls.pointer, box);
      await sleep(300);
      const after = observable(await st());
      results.push({ input: `pointer:${controls.pointer}#${i + 1}`, changed: before !== after });
    }
  }
  const responsive = results.filter((r) => r.changed).map((r) => r.input);
  record("controls_respond", !results.length ? "fail" : responsive.length ? "pass" : "fail",
    !results.length ? "game declared no controls (controls.keys empty and pointer 'none')"
      : responsive.length ? `state changed for ${responsive.length}/${results.length} inputs: ${responsive.join(", ")}`
        : `no declared input changed the reported state (score/progress/player/custom). Inputs tried: ${results.map((r) => r.input).join(", ")}`,
    { results });

  // ------------------------------------------------------------------ gameplay soak
  await ensurePlaying(4000);
  const startState = await st();
  const soakMs = Number(process.env.QA_SOAK_MS || 30000);
  const soakEnd = Date.now() + soakMs;
  const fpsSamples = [];
  let changes = 0;
  let restarts = 0;
  let maxScore = startState?.score ?? 0;
  let progressSeen = new Set([startState?.progress]);
  let lastObs = observable(startState);
  const statuses = new Set();
  let nextShot = 0;
  const shotNames = ["03-gameplay-a", "04-gameplay-b", "05-gameplay-c"];
  const framesStart = startState?.frames ?? 0;
  while (Date.now() < soakEnd) {
    const s = await st();
    if (!s) break;
    statuses.add(s.status);
    if (s.fps) fpsSamples.push(s.fps);
    maxScore = Math.max(maxScore, s.score);
    progressSeen.add(s.progress);
    const o = observable(s);
    if (o !== lastObs) { changes++; lastObs = o; }
    const elapsed = soakMs - (soakEnd - Date.now());
    if (nextShot < shotNames.length && elapsed > (nextShot + 1) * (soakMs / (shotNames.length + 1)) && s.status === "playing") {
      await shot(shotNames[nextShot++]);
    }
    if (s.status !== "playing") {
      if (["game_over", "victory", "level_complete", "menu"].includes(s.status)) restarts++;
      await ensurePlaying(5000);
      continue;
    }
    const box = await canvasBox();
    const usePointer = controls.pointer !== "none" && box && (keys.length === 0 || Math.random() < 0.35);
    if (usePointer) await pointerAction(controls.pointer, box);
    else if (keys.length) {
      // weighted towards holding movement keys; occasionally two keys at once
      const k = keys[Math.floor(Math.random() * keys.length)];
      if (Math.random() < 0.25 && keys.length > 1) {
        const k2 = keys[Math.floor(Math.random() * keys.length)];
        await page.keyboard.down(k); await holdKey(k2, 150 + Math.random() * 300); await page.keyboard.up(k);
      } else await holdKey(k, 120 + Math.random() * 600);
    } else await sleep(300);
  }
  const endState = await st();
  const framesAdvanced = (endState?.frames ?? 0) - framesStart;
  metrics.soak = { seconds: soakMs / 1000, stateChanges: changes, restarts, maxScore, distinctProgress: progressSeen.size,
    statuses: [...statuses], framesAdvanced };
  metrics.avg_fps = fpsSamples.length ? Math.round(fpsSamples.reduce((a, b) => a + b, 0) / fpsSamples.length) : 0;
  const soakErrors = consoleErrors.length + (endState?.errors?.length ?? 0);
  record("gameplay_soak", framesAdvanced > 30 && changes > 0 ? "pass" : "fail",
    `${soakMs / 1000}s of play with declared controls: ${changes} state changes, ${restarts} run end(s), ` +
    `frames advanced ${framesAdvanced}, errors so far ${soakErrors}`);
  record("score_or_progress", maxScore > (startState?.score ?? 0) || progressSeen.size > 1 ? "pass" : "fail",
    `max score ${maxScore} (start ${startState?.score ?? 0}), ${progressSeen.size} distinct progress values during play`);

  // ------------------------------------------------------------------ pause / resume
  await ensurePlaying(5000);
  let paused = null;
  for (const k of ["KeyP", "Escape"]) {
    await page.keyboard.press(k);
    paused = await waitFor((s) => s.status === "paused", 1500);
    if (paused) {
      await shot("06-paused");
      await page.keyboard.press(k);
      const resumed = await waitFor((s) => s.status === "playing", 1500)
        || (await clickButton("resume") && await waitFor((s) => s.status === "playing", 1500));
      record("pause_resume", resumed ? "pass" : "fail", resumed ? `${k} pauses and resumes` : `${k} paused but did not resume`);
      break;
    }
  }
  if (!paused) record("pause_resume", "fail", "neither P nor Escape set status 'paused'");

  // ------------------------------------------------------------------ level complete / victory / game over
  const handlers = (await bridgeInfo())?.handlers ?? [];
  const canWin = handlers.includes("debugWin");
  const canLose = handlers.includes("debugLose");
  if (!canWin || !canLose) {
    record("debug_controls", "fail", `required QA debug handlers missing: ${["debugWin", "debugLose"].filter((h) => !handlers.includes(h)).join(", ")}`);
  } else record("debug_controls", "pass", "debugWin and debugLose registered");

  if (canWin) {
    await ensurePlaying(5000);
    const before = await st();
    await call("debugWin").catch((e) => consoleErrors.push(`debugWin threw: ${e}`));
    metrics.debugUsed.push("debugWin");
    const after = await waitFor((s) => s.status === "level_complete" || s.status === "victory", 5000);
    await sleep(400);
    if (after) await shot(after.status === "victory" ? "08-victory" : "07-level-complete");
    let advanced = after?.status === "victory" && (before?.levelCount ?? 1) <= 1;
    if (after?.status === "level_complete") {
      const ok = await ensurePlaying(6000);
      advanced = !!ok && ok.level > (before?.level ?? 1);
    }
    record("level_complete", after ? (advanced ? "pass" : "fail") : "fail",
      !after ? `debugWin did not reach level_complete/victory (status '${(await st())?.status}')`
        : advanced ? `level ${before?.level} complete -> ${after.status === "victory" ? "victory" : `level ${(await st())?.level}`}`
          : "level complete screen shown but the next level did not start");

    // Victory: keep winning until the final level is done.
    let s = await st();
    let guard = (s?.levelCount ?? 1) + 3;
    while (s && s.status !== "victory" && guard-- > 0) {
      await ensurePlaying(5000);
      await call("debugWin").catch(() => {});
      metrics.debugUsed.push("debugWin");
      s = await waitFor((x) => x.status === "level_complete" || x.status === "victory", 4000);
    }
    if (s?.status === "victory") {
      await sleep(400);
      if (!screenshots.includes("screenshots/08-victory.png")) await shot("08-victory");
      const hasRestart = (await bridgeInfo())?.buttons.includes("restart");
      if (hasRestart) await clickButton("restart"); else await page.keyboard.press("Enter");
      const back = await waitFor((x) => x.status === "playing" || x.status === "menu", 5000);
      record("victory", back ? "pass" : "fail", back ? `final level (${s.levelCount}) -> victory screen -> ${back.status}`
        : "victory screen reached but restart did not work");
    } else record("victory", "fail", `could not reach the victory screen after ${s?.levelCount ?? "?"} level wins`);
  }

  if (canLose) {
    await ensurePlaying(6000);
    await call("debugLose").catch((e) => consoleErrors.push(`debugLose threw: ${e}`));
    metrics.debugUsed.push("debugLose");
    const over = await waitFor((s) => s.status === "game_over", 5000);
    await sleep(400);
    if (over) await shot("09-game-over");
    let restarted = null;
    if (over) {
      const ids = (await bridgeInfo())?.buttons ?? [];
      if (ids.includes("restart")) await clickButton("restart"); else await page.keyboard.press("Enter");
      restarted = await waitFor((s) => s.status === "playing" || s.status === "menu", 5000);
    }
    record("game_over", over && restarted ? "pass" : "fail",
      !over ? `debugLose did not reach game_over (status '${(await st())?.status}')`
        : restarted ? `game over screen -> restart -> ${restarted.status}` : "game over shown but restart did not work");
  }

  // ------------------------------------------------------------------ mobile layout
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    deviceScaleFactor: 1 });
  const m = await ctx.newPage();
  const mobileErrors = [];
  wire(m, mobileErrors);
  await m.goto(URL_, { waitUntil: "load", timeout: 30000 });
  const mReady = await m.waitForFunction(() => window.__GAMEFORGE__?.ready === true, null, { timeout: 20000 })
    .then(() => true).catch(() => false);
  await sleep(1200);
  const mb = await canvasBox(m);
  await shot("10-mobile", m);
  const fits = mb && mb.x >= -1 && mb.y >= -1 && mb.x + mb.w <= 391 && mb.y + mb.h <= 845 && (mb.w >= 300 || mb.h >= 600);
  const touchOk = controls.pointer && controls.pointer !== "none";
  record("mobile_layout", mReady && fits ? (touchOk ? "pass" : "warn") : "fail",
    !mReady ? "game did not boot on a mobile viewport"
      : !fits ? `canvas does not fit a 390x844 screen: ${JSON.stringify(mb)}`
        : touchOk ? `canvas fits mobile (${Math.round(mb.w)}x${Math.round(mb.h)}), pointer controls '${controls.pointer}'`
          : "canvas fits mobile, but the game declares no pointer/touch controls");
  consoleErrors.push(...mobileErrors.map((e) => `[mobile] ${e}`));
  await ctx.close();
} catch (e) {
  record("playtest_fatal", "fail", `playtest aborted: ${String(e?.stack || e).slice(0, 1200)}`);
}

// ------------------------------------------------------------------ errors + performance
const bridgeErrors = (await st())?.errors ?? [];
const allErrors = [...consoleErrors, ...bridgeErrors.map((e) => `[bridge] ${e}`)];
record("no_console_errors", allErrors.length ? "fail" : "pass",
  allErrors.length ? `${allErrors.length} error(s): ${allErrors.slice(0, 3).join(" | ")}` : "no uncaught errors",
  { errors: allErrors.slice(0, 20) });
if (failedRequests.length) record("network", "fail", `failed requests: ${failedRequests.slice(0, 5).join(", ")}`);
if (metrics.avg_fps !== undefined) {
  record("performance", metrics.avg_fps >= 30 ? "pass" : "warn", `average ${metrics.avg_fps} fps (software renderer)`);
}
metrics.duration_ms = Date.now() - t0;
fs.writeFileSync(path.join(outDir, "playtest.json"), JSON.stringify({ checks, screenshots, metrics, consoleErrors: allErrors,
  controls: info?.controls ?? null, title: info?.title ?? null }, null, 2));
await browser.close();
server.close();
console.log(`playtest finished in ${metrics.duration_ms} ms: ${checks.filter((c) => c.status === "pass").length}/${checks.length} passed`);
