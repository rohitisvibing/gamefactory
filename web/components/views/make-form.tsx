"use client";
import { useEffect, useRef, useState } from "react";
import { Hammer, SlidersHorizontal } from "lucide-react";
import { api, API_URL, type Project } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";

const EMPTY = { title: "", genre: "", theme: "", difficulty: "normal", platform: "web_responsive", level_count: "",
  max_fix_iterations: "3", inject_defect: "none", max_cost: "" };

/** The API needs a title; without one, use the opening words of the description. */
function titleFrom(description: string) {
  const words = description.trim().replace(/\s+/g, " ").split(" ").slice(0, 5).join(" ").replace(/[.,:;!?]+$/, "");
  return words.slice(0, 60);
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="block"><span className="text-sm text-muted-foreground">{label}</span>{children}</label>;
}

export function MakeForm({ onMade }: { onMade: (id: string) => void }) {
  const [description, setDescription] = useState("");
  const [f, setF] = useState(EMPTY);
  const [approve, setApprove] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cap, setCap] = useState<number | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [k]: e.target.value }));

  useEffect(() => {
    api<{ budgets: { max_cost_usd_per_project: number } }>("/api/settings").then((s) => setCap(s.budgets.max_cost_usd_per_project)).catch(() => {});
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (description.trim().length < 3) return box.current?.focus();
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = {
        title: f.title.trim() || titleFrom(description), description, genre: f.genre.trim() || "auto", theme: f.theme,
        difficulty: f.difficulty, platform: f.platform, require_approval: approve, inject_defect: f.inject_defect,
      };
      if (f.max_fix_iterations) body.max_fix_iterations = Number(f.max_fix_iterations);
      if (f.level_count) body.level_count = Number(f.level_count);
      if (f.max_cost) body.budgets = { max_cost_usd_per_project: Number(f.max_cost) };
      const p = await api<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) });
      for (const file of files) {
        const fd = new FormData();
        fd.append("file", file);
        const r = await fetch(`${API_URL}/api/projects/${p.id}/references`, { method: "POST", body: fd });
        if (!r.ok) setError(`The game is being made, but ${file.name} couldn’t be attached.`);
      }
      setDescription(""); setF(EMPTY); setApprove(false); setFiles([]); setOpen(false);
      onMade(p.id);
    } catch (err) {
      setError(`The game wasn’t started. ${err instanceof Error ? err.message : err}`);
    } finally {
      setBusy(false);
    }
  }

  const limit = f.max_cost ? Number(f.max_cost) : cap;
  return (
    <form onSubmit={submit}>
      <label htmlFor="description" className="sr-only">Describe a game</label>
      <textarea id="description" ref={box} value={description} onChange={(e) => setDescription(e.target.value)} rows={2} maxLength={8000}
        placeholder="Describe a game"
        className="field-sizing-content block max-h-[60vh] min-h-24 w-full resize-none bg-transparent text-[2rem] leading-tight outline-none placeholder:text-muted-foreground md:min-h-28 md:text-[3.5rem]" />
      <div className="mt-6 flex flex-wrap items-center justify-between gap-4">
        <button type="button" className="flex items-center gap-2" aria-expanded={open} aria-controls="options" onClick={() => setOpen((o) => !o)}><SlidersHorizontal className="size-4" />Options</button>
        <div className="flex items-center gap-6">
          {limit !== null && <span className="text-muted-foreground">Up to ${limit}</span>}
          <Button type="submit" size="lg" disabled={busy}><Hammer />{busy ? "Starting" : "Make game"}</Button>
        </div>
      </div>
      {error && <p role="alert" className="mt-6 text-destructive">{error}</p>}
      <div id="options" hidden={!open}>
        <div className="mt-10 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Name"><input className="field" maxLength={200} value={f.title} onChange={set("title")} /></Field>
          <Field label="Genre"><input className="field" maxLength={40} value={f.genre} onChange={set("genre")} /></Field>
          <Field label="Look"><input className="field" maxLength={200} value={f.theme} onChange={set("theme")} /></Field>
          <Field label="Difficulty"><select className="field" value={f.difficulty} onChange={set("difficulty")}>
            <option value="easy">Easy</option><option value="normal">Normal</option><option value="hard">Hard</option></select></Field>
          <Field label="Played on"><select className="field" value={f.platform} onChange={set("platform")}>
            <option value="web_responsive">Computer and phone</option><option value="web_desktop">Computer</option><option value="web_mobile">Phone</option></select></Field>
          <Field label="Levels"><input className="field" type="number" min={1} max={30} value={f.level_count} onChange={set("level_count")} /></Field>
          <Field label="Spending limit in dollars"><input className="field" type="number" min={0.5} step={0.5} placeholder={cap ? String(cap) : ""} value={f.max_cost} onChange={set("max_cost")} /></Field>
          <Field label="Repair rounds allowed"><input className="field" type="number" min={0} max={6} value={f.max_fix_iterations} onChange={set("max_fix_iterations")} /></Field>
          <Field label="Plant a bug to test QA"><select className="field" value={f.inject_defect} onChange={set("inject_defect")}>
            <option value="none">None</option><option value="code_type_error">Type error</option><option value="runtime_error">Crash while playing</option></select></Field>
          <div>
            <Field label="Reference images"><input className="field text-sm file:mr-4 file:border-0 file:bg-transparent file:font-semibold" type="file" accept="image/*" multiple
              key={files.length ? "some" : "none"} onChange={(e) => setFiles((cur) => [...cur, ...Array.from(e.target.files ?? [])])} /></Field>
            {files.map((x, i) => <button key={i} type="button" className="link mt-2 mr-4 text-sm" onClick={() => setFiles(files.filter((_, j) => j !== i))}>Remove {x.name}</button>)}
          </div>
          <label className="flex items-center justify-between gap-4 self-end py-2">Ask me before release<Switch checked={approve} onCheckedChange={setApprove} /></label>
        </div>
      </div>
    </form>
  );
}
