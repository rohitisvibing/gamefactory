/** Synthesised sound effects via WebAudio - no audio assets required. */

export class SynthAudio {
  private ctx: AudioContext | null = null;
  muted = false;

  private ac(): AudioContext | null {
    if (this.muted) return null;
    try {
      if (!this.ctx) {
        const Ctor = (globalThis as any).AudioContext || (globalThis as any).webkitAudioContext;
        if (!Ctor) return null;
        this.ctx = new Ctor();
      }
      if (this.ctx!.state === "suspended") void this.ctx!.resume();
      return this.ctx;
    } catch {
      return null;
    }
  }

  private tone(freq: number, dur: number, type: OscillatorType = "sine", gain = 0.15, slide = 0, delay = 0): void {
    const ac = this.ac();
    if (!ac) return;
    const t0 = ac.currentTime + delay;
    const osc = ac.createOscillator();
    const g = ac.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t0);
    if (slide) osc.frequency.exponentialRampToValueAtTime(Math.max(40, freq + slide), t0 + dur);
    g.gain.setValueAtTime(gain, t0);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    osc.connect(g).connect(ac.destination);
    osc.start(t0);
    osc.stop(t0 + dur + 0.02);
  }

  shoot(): void {
    this.tone(520, 0.12, "triangle", 0.08, 380);
  }
  bounce(): void {
    this.tone(300, 0.05, "square", 0.04);
  }
  land(): void {
    this.tone(180, 0.08, "sine", 0.08, -60);
  }
  pop(n: number, combo: number): void {
    const base = 600 + Math.min(combo, 8) * 60;
    for (let i = 0; i < Math.min(n, 6); i++) this.tone(base + i * 90, 0.09, "sine", 0.09, 200, i * 0.035);
  }
  drop(): void {
    this.tone(700, 0.3, "triangle", 0.06, -500);
  }
  powerUp(): void {
    [660, 880, 1100].forEach((f, i) => this.tone(f, 0.12, "sawtooth", 0.05, 0, i * 0.06));
  }
  levelUp(): void {
    [523, 659, 784, 1046].forEach((f, i) => this.tone(f, 0.22, "triangle", 0.1, 0, i * 0.11));
  }
  lose(): void {
    [392, 330, 262].forEach((f, i) => this.tone(f, 0.3, "sawtooth", 0.06, -40, i * 0.18));
  }
  click(): void {
    this.tone(880, 0.05, "square", 0.05);
  }
}
