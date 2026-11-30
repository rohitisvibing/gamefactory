/** Synthesised sound effects (WebAudio). No audio files needed. Muted with `?mute` or setMuted(true). */

export type SfxName =
  | "click" | "jump" | "shoot" | "laser" | "hit" | "hurt" | "explode" | "coin" | "pickup" | "powerup"
  | "step" | "bounce" | "place" | "match" | "combo" | "levelup" | "win" | "lose" | "alarm" | "whoosh";

let ctx: AudioContext | null = null;
let muted = typeof location !== "undefined" && new URLSearchParams(location.search).has("mute");

export function setMuted(value: boolean): void {
  muted = value;
}

export function isMuted(): boolean {
  return muted;
}

function ac(): AudioContext | null {
  if (muted) return null;
  try {
    if (!ctx) {
      const Ctor = (globalThis as any).AudioContext || (globalThis as any).webkitAudioContext;
      if (!Ctor) return null;
      ctx = new Ctor() as AudioContext;
    }
    if (ctx.state === "suspended") void ctx.resume();
    return ctx;
  } catch {
    return null;
  }
}

/** Play a raw tone. `slide` bends the pitch by that many Hz over the duration. */
export function tone(freq: number, dur = 0.1, type: OscillatorType = "sine", gain = 0.1, slide = 0, delay = 0): void {
  const a = ac();
  if (!a) return;
  const t0 = a.currentTime + delay;
  const osc = a.createOscillator();
  const g = a.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t0);
  if (slide) osc.frequency.exponentialRampToValueAtTime(Math.max(30, freq + slide), t0 + dur);
  g.gain.setValueAtTime(gain, t0);
  g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
  osc.connect(g).connect(a.destination);
  osc.start(t0);
  osc.stop(t0 + dur + 0.02);
}

function noise(dur = 0.2, gain = 0.12): void {
  const a = ac();
  if (!a) return;
  const len = Math.floor(a.sampleRate * dur);
  const buf = a.createBuffer(1, len, a.sampleRate);
  const d = buf.getChannelData(0);
  for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / len);
  const src = a.createBufferSource();
  const g = a.createGain();
  g.gain.value = gain;
  src.buffer = buf;
  src.connect(g).connect(a.destination);
  src.start();
}

const SFX: Record<SfxName, () => void> = {
  click: () => tone(880, 0.05, "square", 0.05),
  jump: () => tone(300, 0.18, "square", 0.07, 500),
  shoot: () => tone(620, 0.1, "triangle", 0.07, -300),
  laser: () => tone(1400, 0.15, "sawtooth", 0.05, -1100),
  hit: () => tone(180, 0.08, "square", 0.08, -80),
  hurt: () => tone(220, 0.3, "sawtooth", 0.08, -150),
  explode: () => noise(0.4, 0.15),
  coin: () => [988, 1319].forEach((f, i) => tone(f, 0.09, "square", 0.05, 0, i * 0.07)),
  pickup: () => tone(660, 0.12, "triangle", 0.08, 440),
  powerup: () => [523, 659, 784, 1047].forEach((f, i) => tone(f, 0.1, "triangle", 0.07, 0, i * 0.06)),
  step: () => tone(120, 0.04, "sine", 0.05),
  bounce: () => tone(400, 0.06, "sine", 0.07, 120),
  place: () => tone(330, 0.06, "triangle", 0.07),
  match: () => [660, 880].forEach((f, i) => tone(f, 0.1, "sine", 0.08, 0, i * 0.05)),
  combo: () => [784, 988, 1175].forEach((f, i) => tone(f, 0.1, "sine", 0.08, 0, i * 0.05)),
  levelup: () => [523, 659, 784, 1047].forEach((f, i) => tone(f, 0.2, "triangle", 0.09, 0, i * 0.1)),
  win: () => [523, 659, 784, 1047, 1319].forEach((f, i) => tone(f, 0.25, "triangle", 0.09, 0, i * 0.12)),
  lose: () => [392, 330, 262].forEach((f, i) => tone(f, 0.3, "sawtooth", 0.06, -40, i * 0.18)),
  alarm: () => [880, 660, 880].forEach((f, i) => tone(f, 0.12, "square", 0.05, 0, i * 0.14)),
  whoosh: () => tone(800, 0.25, "sine", 0.05, -600),
};

export function sfx(name: SfxName): void {
  try {
    SFX[name]();
  } catch {
    /* audio is best-effort */
  }
}
