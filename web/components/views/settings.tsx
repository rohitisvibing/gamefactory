"use client";
 
import { useEffect, useState } from "react";
import { api, API_URL, type Dashboard } from "@/lib/api";
import { fmtDuration } from "@/lib/format";
import { useSystemStatus } from "@/components/gf/app-shell";
import { agentName } from "@/components/gf/tiles";
import { Button } from "@/components/ui/button";

type Agents = { tools: Record<string, string>; agents: { id: string; name: string; description: string; inputs: string[]; outputs: string[]; uses_llm: boolean; tools: string[]; model: string | null }[] };
type Settings = Record<string, any>;

const LIMITS: Record<string, string> = { max_cost_usd_per_project: "Dollars per game", max_cost_usd_per_task: "Dollars per step",
  max_tokens_per_task: "Tokens per step", max_llm_calls_per_task: "AI calls per step", max_images_per_task: "Images per step" };
const KEYS: Record<string, string> = { ANTHROPIC_API_KEY: "Anthropic", OPENAI_API_KEY: "OpenAI", IMAGE_API_KEY: "Image service", GEMINI_API_KEY: "Gemini", VERCEL_TOKEN: "Vercel" };

function Section({ title, note, children, onSave, saving, saved }: { title: string; note?: string; children: React.ReactNode; onSave?: () => void; saving?: boolean; saved?: boolean }) {
  return (
    <section className="grid gap-x-10 gap-y-6 lg:grid-cols-[12rem_1fr]">
      <h2 className="text-xl font-semibold">{title}</h2>
      <div className="min-w-0 max-w-3xl">
        {children}
        {note && <p className="mt-6 max-w-[64ch] text-muted-foreground">{note}</p>}
        {onSave && <div className="mt-8 flex items-center gap-6"><Button variant="outline" onClick={onSave} disabled={saving}>Save</Button><span role="status">{saved ? "Saved" : ""}</span></div>}
      </div>
    </section>
  );
}

function Rows({ rows }: { rows: [string, React.ReactNode][] }) {
  return <dl className="grid grid-cols-[minmax(7rem,9rem)_1fr] sm:grid-cols-[14rem_1fr] gap-x-6 gap-y-3">{rows.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted-foreground">{k}</dt><dd className="min-w-0 break-words">{v}</dd></div>)}</dl>;
}

function Num({ label, ...props }: { label: string } & React.ComponentProps<"input">) {
  return <label className="grid grid-cols-[1fr_5rem] items-center gap-6"><span>{label}</span><input type="number" className="field" {...props} /></label>;
}

export function SettingsView() {
  const [dash, setDash] = useState<Dashboard | null>(null);
  const [s, setS] = useState<Settings | null>(null);
  const [agents, setAgents] = useState<Agents | null>(null);
  const [saving, setSaving] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const { status } = useSystemStatus(15000);

  useEffect(() => {
    api<Settings>("/api/settings").then(setS).catch((e) => setErr(e.message));
    api<Agents>("/api/agents").then(setAgents).catch((e) => setErr(e.message));
    api<Dashboard>("/api/dashboard").then(setDash).catch(() => {});
  }, []);

  const save = async (key: string) => {
    if (!s) return;
    setSaving(key); setErr(null);
    try { await api(`/api/settings/${key}`, { method: "PUT", body: JSON.stringify({ value: s[key] }) }); setSaved(key); setTimeout(() => setSaved(null), 2000); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setSaving(null); }
  };
  const upd = (key: string, fn: (v: any) => any) => setS((cur) => cur && { ...cur, [key]: fn(structuredClone(cur[key])) });

  if (!s || !agents) return err ? <p className="page text-destructive">Settings couldn’t be loaded. {err}</p> : null;
  const env = s.environment;
  const tools = Object.keys(agents.tools);
  const sec = (key: string) => ({ onSave: () => save(key), saving: saving === key, saved: saved === key });
  const noModel = env.llm_provider === "deterministic";
  return (
    <div className="page space-y-24 pb-24">
      <h1 className="text-[2rem] leading-tight font-semibold">Settings</h1>
      {err && <p role="alert" className="text-destructive">That wasn’t saved. {err}</p>}

      <Section title="Models and keys" note="Keys are set in the .env file. Restart the API and workers after changing them.">
        <Rows rows={[
          ["Writing and code", noModel ? <span key="m" className="text-destructive">None. Games can’t be made without one.</span> : env.llm_model],
          ["Images", env.image_provider === "procedural" ? "Placeholder shapes, not AI" : env.image_model],
          ["Build sandbox", status?.sandbox.available ? (status.sandbox.isolated ? "Isolated, working" : "Working, not isolated") : status?.sandbox.message ?? "Checking"],
          ["Publishing", env.deploy_provider === "local" ? "This computer only" : `${env.deploy_provider}. ${status?.deploy.message ?? ""}`],
          ...Object.entries(env.secrets as Record<string, boolean>).map(([k, v]): [string, React.ReactNode] => [`${KEYS[k] ?? k} key`, v ? "Set" : "Not set"]),
        ]} />
      </Section>

      <Section title="Limits" {...sec("budgets")}>
        <div className="max-w-md space-y-3">{Object.keys(s.budgets).map((k) => <Num key={k} label={LIMITS[k] ?? k} step="any" min={0} value={s.budgets[k]} onChange={(e) => upd("budgets", (v) => ({ ...v, [k]: Number(e.target.value) }))} />)}</div>
      </Section>

      <Section title="Agents" note="Leave a model blank to use the main one." {...sec("agent_models")}>
        <div className="max-w-xl space-y-3">{agents.agents.filter((a) => a.uses_llm).map((a) => (
          <label key={a.id} className="grid grid-cols-[8rem_1fr] items-center gap-6"><span>{agentName(a.id, a.name)}</span>
            <input className="field" placeholder={env.llm_model} value={s.agent_models[a.id] ?? ""} onChange={(e) => upd("agent_models", (v) => { if (e.target.value) v[a.id] = e.target.value; else delete v[a.id]; return v; })} /></label>))}</div>
      </Section>

      <Section title="Attempts" note="How many times a step is tried before the game fails." {...sec("retry_policy")}>
        <div className="grid gap-x-10 gap-y-3 sm:grid-cols-2">{["default", ...agents.agents.map((a) => a.id)].map((k) => (
          <Num key={k} label={k === "default" ? "Every agent" : agentName(k)} min={1} max={10} placeholder={String(k === "default" ? 3 : s.retry_policy.max_attempts?.default ?? 3)} value={s.retry_policy.max_attempts?.[k] ?? ""}
            onChange={(e) => upd("retry_policy", (v) => { v.max_attempts ??= {}; if (e.target.value) v.max_attempts[k] = Number(e.target.value); else delete v.max_attempts[k]; return v; })} />))}</div>
      </Section>

      <Section title="Workers" {...sec("worker")}>
        <div className="max-w-md space-y-3">
          <Num label="Steps at once, per worker" min={1} max={32} value={s.worker.concurrency} onChange={(e) => upd("worker", (v) => ({ ...v, concurrency: Number(e.target.value) }))} />
          <p className="grid grid-cols-[1fr_5rem] gap-6"><span>Running now</span><span>{status?.workers.length ?? 0}</span></p>
        </div>
      </Section>

      <Section title="Tools" note="An agent can only use the tools ticked for it." {...sec("tool_permissions")}>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tools each agent can use">
          <table className="w-full min-w-[46rem] text-left"><thead><tr><th scope="col" className="pb-4 font-normal text-muted-foreground">Agent</th>
            {tools.map((t) => <th key={t} scope="col" title={agents.tools[t]} className="px-2 pb-4 align-bottom text-sm font-normal text-muted-foreground">{t === "llm" ? "AI" : t.replaceAll("_", " ")}</th>)}</tr></thead>
            <tbody>{agents.agents.map((a) => <tr key={a.id}><th scope="row" className="py-2 pr-4 font-normal">{agentName(a.id, a.name)}</th>
              {tools.map((t) => { const on = (s.tool_permissions[a.id] ?? []).includes(t); return (
                <td key={t} className="px-2"><input type="checkbox" aria-label={`${agentName(a.id, a.name)}: ${t}`} checked={on} className="size-4 accent-[var(--bottle)]"
                  onChange={() => upd("tool_permissions", (v) => { const cur = new Set(v[a.id] ?? []); if (on) cur.delete(t); else cur.add(t); v[a.id] = [...cur]; return v; })} /></td>); })}</tr>)}</tbody></table>
        </div>
      </Section>

      {dash && <Section title="Totals">
        <Rows rows={[["Games", dash.projects_total], ["Ready to play", dash.completed], ["Failed", dash.failed], ["Being made", dash.active_jobs],
          ["Files", dash.artifacts_total.toLocaleString()], ["Average time", fmtDuration(dash.avg_generation_seconds)], ["Estimated spend", `$${dash.total_cost_usd.toFixed(2)}`]]} />
      </Section>}
      <a className="link inline-block" href={`${API_URL}/docs`} target="_blank" rel="noreferrer">API reference</a>
    </div>
  );
}
