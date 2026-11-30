"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ChevronDown, ImagePlus, Loader2, Rocket, X } from "lucide-react";
import { api, API_URL, type Project } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";

const EXAMPLES = [
  { title: "Lantern Knight", description: "A side-scrolling pixel-art platformer where a small knight with a lantern explores a haunted castle. Double jump, wall slide, ghosts that only move when you look away, collectible soul gems, a boss at the end of level 3. 3 levels.", theme: "haunted castle at night" },
  { title: "Orbital Defense", description: "A top-down arena shooter: pilot a tiny ship around a planet, aim with the mouse and shoot waves of alien drones. Shield pickups, a dash with cooldown, and a mothership boss on the final wave. 5 waves.", theme: "neon deep space" },
  { title: "Garden Merge", description: "A cozy grid puzzle: drag to swap seed tiles, match 3 or more to grow flowers, chain combos to fill the bloom meter before you run out of moves. 6 levels.", theme: "watercolor cottage garden" },
];

function Select({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: { id: string; label: string }[] }) {
  return (
    <div className="relative">
      <select value={value} onChange={(e) => onChange(e.target.value)}
        className="h-9 w-full appearance-none rounded-lg border border-input bg-transparent px-3 pr-8 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30">
        {options.map((o) => <option key={o.id} value={o.id} className="bg-popover">{o.label}</option>)}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2.5 top-2.5 size-4 text-muted-foreground" />
    </div>
  );
}

export function NewGameView() {
  const router = useRouter();
  const [f, setF] = useState({ title: "", description: "", genre: "auto", theme: "", difficulty: "normal", platform: "web_responsive",
    level_count: "", require_approval: false, max_fix_iterations: "3", inject_defect: "none", max_cost: "" });
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [advanced, setAdvanced] = useState(false);
  const set = (k: keyof typeof f, v: any) => setF((s) => ({ ...s, [k]: v }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, any> = {
        title: f.title, description: f.description, genre: f.genre, theme: f.theme, difficulty: f.difficulty,
        platform: f.platform, require_approval: f.require_approval, inject_defect: f.inject_defect,
        max_fix_iterations: Number(f.max_fix_iterations),
      };
      if (f.level_count) body.level_count = Number(f.level_count);
      if (f.max_cost) body.budgets = { max_cost_usd_per_project: Number(f.max_cost) };
      const p = await api<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) });
      for (const file of files) {
        const fd = new FormData();
        fd.append("file", file);
        await fetch(`${API_URL}/api/projects/${p.id}/references`, { method: "POST", body: fd });
      }
      router.push(`/?submitted=${p.id}`);
    } catch (err: any) {
      setError(err.message || String(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl p-6">
      <h1 className="text-xl font-semibold tracking-tight">New game request</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        Describe the game. The request becomes a persistent production job and you go straight back to the factory floor. Agents keep working in the background.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        {EXAMPLES.map((ex) => (
          <button key={ex.title} type="button" onClick={() => setF((s) => ({ ...s, ...ex }))}
            className="rounded-full border border-border px-3 py-1 text-xs text-muted-foreground transition-colors hover:border-violet-400/50 hover:text-foreground">
            {ex.title}
          </button>
        ))}
      </div>
      <form onSubmit={submit} className="mt-5 space-y-5 rounded-xl border border-border bg-card/50 p-5">
        <div className="grid gap-2">
          <Label htmlFor="title">Game title</Label>
          <Input id="title" required maxLength={200} value={f.title} onChange={(e) => set("title", e.target.value)} placeholder="Lantern Knight" />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="desc">Description</Label>
          <Textarea id="desc" required minLength={3} rows={5} value={f.description} onChange={(e) => set("description", e.target.value)}
            placeholder="Describe the 2D game you want: genre, how it plays, controls, characters, setting, levels, anything that must be in it." />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="grid gap-2">
            <Label htmlFor="genre">Genre (optional)</Label>
            <Input id="genre" maxLength={40} value={f.genre === "auto" ? "" : f.genre} onChange={(e) => set("genre", e.target.value || "auto")} placeholder="inferred from the description" />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="theme">Visual theme</Label>
            <Input id="theme" value={f.theme} onChange={(e) => set("theme", e.target.value)} placeholder="haunted castle at night" />
          </div>
          <div className="grid gap-2">
            <Label>Difficulty</Label>
            <div className="grid grid-cols-3 gap-1 rounded-lg border border-input p-1">
              {["easy", "normal", "hard"].map((d) => (
                <button type="button" key={d} onClick={() => set("difficulty", d)}
                  className={cn("rounded-md py-1 text-xs capitalize transition-colors", f.difficulty === d ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-accent")}>{d}</button>
              ))}
            </div>
          </div>
          <div className="grid gap-2">
            <Label>Target platform</Label>
            <Select value={f.platform} onChange={(v) => set("platform", v)} options={[
              { id: "web_responsive", label: "Web (responsive)" }, { id: "web_desktop", label: "Web desktop" }, { id: "web_mobile", label: "Web mobile" }]} />
          </div>
        </div>
        <div className="grid gap-2">
          <Label>Reference images (optional)</Label>
          <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-input px-3 py-3 text-xs text-muted-foreground hover:border-violet-400/50">
            <ImagePlus className="size-4" />
            <span>Attach images. They are stored as artifacts with provenance “user”.</span>
            <input type="file" accept="image/*" multiple className="hidden" onChange={(e) => setFiles([...files, ...Array.from(e.target.files ?? [])])} />
          </label>
          {files.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {files.map((file, i) => (
                <span key={i} className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs">
                  {file.name}<button type="button" onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="size-3" /></button>
                </span>
              ))}
            </div>
          )}
        </div>

        <button type="button" onClick={() => setAdvanced((a) => !a)} className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
          <ChevronDown className={cn("size-3.5 transition-transform", advanced && "rotate-180")} /> Advanced configuration
        </button>
        {advanced && (
          <div className="grid gap-4 rounded-lg border border-border bg-background/40 p-4 sm:grid-cols-2">
            <div className="grid gap-2">
              <Label htmlFor="lc">Level count override</Label>
              <Input id="lc" type="number" min={1} max={30} value={f.level_count} onChange={(e) => set("level_count", e.target.value)} placeholder="from description" />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="fx">Max QA fix iterations</Label>
              <Input id="fx" type="number" min={0} max={6} value={f.max_fix_iterations} onChange={(e) => set("max_fix_iterations", e.target.value)} />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="cost">Cost budget (USD, project)</Label>
              <Input id="cost" type="number" min={0} step="0.5" value={f.max_cost} onChange={(e) => set("max_cost", e.target.value)} placeholder="default 5" />
            </div>
            <div className="grid gap-2">
              <Label>QA self-test (inject a defect)</Label>
              <Select value={f.inject_defect} onChange={(v) => set("inject_defect", v)} options={[
                { id: "none", label: "None" }, { id: "code_type_error", label: "Type error in the game code" },
                { id: "runtime_error", label: "Runtime exception during play" }]} />
            </div>
            <label className="flex items-center justify-between gap-3 rounded-lg border border-border p-3 sm:col-span-2">
              <div>
                <div className="text-sm">Manual approval before release</div>
                <div className="text-xs text-muted-foreground">The release task waits in “awaiting approval” until you approve it.</div>
              </div>
              <Switch checked={f.require_approval} onCheckedChange={(v: boolean) => set("require_approval", v)} />
            </label>
          </div>
        )}
        {error && <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">{error}</div>}
        <div className="flex justify-end">
          <Button type="submit" size="lg" disabled={busy} className="gap-2">
            {busy ? <Loader2 className="size-4 animate-spin" /> : <Rocket className="size-4" />} Start production
          </Button>
        </div>
      </form>
    </div>
  );
}
