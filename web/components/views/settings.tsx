"use client";
import { useEffect, useState } from "react";
import { Check, KeyRound, Loader2, Save } from "lucide-react";
import { api } from "@/lib/api";
import { AgentIcon } from "@/components/gf/status";
import { useSystemStatus } from "@/components/gf/app-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

type Agents = { tools: Record<string, string>; agents: { id: string; name: string; description: string; inputs: string[]; outputs: string[]; uses_llm: boolean; tools: string[]; model: string | null }[] };
type Settings = Record<string, any>;

function Section({ title, desc, children, onSave, saving, saved }: { title: string; desc: string; children: React.ReactNode; onSave?: () => void; saving?: boolean; saved?: boolean }) {
  return (
    <section className="rounded-xl border border-border bg-card/40">
      <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-3.5">
        <div><h2 className="text-sm font-medium">{title}</h2><p className="mt-0.5 text-xs text-muted-foreground">{desc}</p></div>
        {onSave && <Button size="sm" variant="outline" onClick={onSave} disabled={saving} className="gap-1">{saving ? <Loader2 className="size-3.5 animate-spin" /> : saved ? <Check className="size-3.5 text-emerald-400" /> : <Save className="size-3.5" />}Save</Button>}
      </div>
      <div className="p-5">{children}</div>
    </section>
  );
}

export function SettingsView() {
  const [s, setS] = useState<Settings | null>(null);
  const [agents, setAgents] = useState<Agents | null>(null);
  const [saving, setSaving] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const { status } = useSystemStatus(15000);

  useEffect(() => {
    api<Settings>("/api/settings").then(setS);
    api<Agents>("/api/agents").then(setAgents);
  }, []);

  const save = async (key: string) => {
    if (!s) return;
    setSaving(key); setErr(null);
    try { await api(`/api/settings/${key}`, { method: "PUT", body: JSON.stringify({ value: s[key] }) }); setSaved(key); setTimeout(() => setSaved(null), 2000); }
    catch (e: any) { setErr(e.message); } finally { setSaving(null); }
  };
  const upd = (key: string, fn: (v: any) => any) => setS((cur) => cur && { ...cur, [key]: fn(structuredClone(cur[key])) });

  if (!s || !agents) return <div className="p-6 text-sm text-muted-foreground">Loading configuration…</div>;
  const env = s.environment;
  const toolIds = Object.keys(agents.tools);

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Agents & harness</h1>
        <p className="text-sm text-muted-foreground">Runtime configuration for the agent workforce. Secrets are read from environment variables only and are never shown or stored here.</p>
      </div>
      {err && <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">{err}</div>}

      <Section title="Providers" desc="Configured through environment variables (.env / docker compose). Restart the API and workers after changing them.">
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
          {[
            { k: "LLM", v: env.llm_provider, m: env.llm_provider === "deterministic" ? "rule-based fallback" : env.llm_model, ok: env.llm_provider !== "deterministic", hint: "ANTHROPIC_API_KEY or OPENAI_API_KEY (+ OPENAI_BASE_URL for compatible endpoints)" },
            { k: "Image generation", v: env.image_provider, m: env.image_provider === "procedural" ? "Pillow renderer (labelled procedural)" : env.image_model, ok: env.image_provider !== "procedural", hint: "OPENAI_API_KEY / IMAGE_API_KEY (+ IMAGE_BASE_URL), or GEMINI_API_KEY; IMAGE_PROVIDER picks one" },
            { k: "Sandbox", v: env.sandbox_mode, m: status?.sandbox.message ?? "", ok: env.sandbox_mode === "docker" && !!status?.sandbox.available, hint: "SANDBOX_MODE=docker and build the gameforge-sandbox image" },
            { k: "Deployment", v: env.deploy_provider, m: status?.deploy.message ?? "", ok: env.deploy_provider !== "local" && !!status?.deploy.configured, hint: "DEPLOY_PROVIDER=vercel (VERCEL_TOKEN) or s3 (DEPLOY_S3_*)" },
          ].map((p) => (
            <div key={p.k} className={cn("rounded-lg border p-3", p.ok ? "border-emerald-500/25" : "border-amber-500/25")}>
              <div className="text-[11px] uppercase tracking-wider text-muted-foreground">{p.k}</div>
              <div className="mt-1 font-mono text-sm">{p.v}</div>
              <div className="mt-0.5 text-[11px] text-muted-foreground">{p.m}</div>
              {!p.ok && <div className="mt-2 text-[11px] text-amber-300/90">Configure: {p.hint}</div>}
            </div>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {Object.entries(env.secrets as Record<string, boolean>).map(([k, v]) => (
            <span key={k} className={cn("inline-flex items-center gap-1 rounded-md border px-2 py-1 font-mono text-[11px]", v ? "border-emerald-500/25 text-emerald-300" : "border-border text-muted-foreground")}>
              <KeyRound className="size-3" />{k}: {v ? "set" : "not set"}
            </span>
          ))}
        </div>
      </Section>

      <Section title="Agent models" desc="Per-agent model override. Leave blank for the default model; enter “deterministic” to force the rule-based strategy for that agent."
        onSave={() => save("agent_models")} saving={saving === "agent_models"} saved={saved === "agent_models"}>
        <div className="grid gap-2 md:grid-cols-2">
          {agents.agents.map((a) => (
            <div key={a.id} className="flex items-center gap-3 rounded-lg border border-border/70 px-3 py-2">
              <AgentIcon agent={a.id} className="size-4 text-muted-foreground" />
              <div className="min-w-0 flex-1"><div className="text-xs font-medium">{a.name}</div><div className="truncate text-[11px] text-muted-foreground">{a.description}</div></div>
              {a.uses_llm ? (
                <Input className="h-7 w-44 font-mono text-[11px]" placeholder={env.llm_model} value={s.agent_models[a.id] ?? ""}
                  onChange={(e) => upd("agent_models", (v) => { if (e.target.value) v[a.id] = e.target.value; else delete v[a.id]; return v; })} />
              ) : <span className="w-44 text-right text-[11px] text-muted-foreground">tool-driven (no LLM)</span>}
            </div>
          ))}
        </div>
      </Section>

      <Section title="Tool permissions" desc="Which tools each agent may invoke through the harness. Calls outside an agent's allow-list fail with a permission error."
        onSave={() => save("tool_permissions")} saving={saving === "tool_permissions"} saved={saved === "tool_permissions"}>
        <div className="gf-scroll overflow-x-auto">
          <table className="w-full text-xs">
            <thead><tr><th className="py-1.5 text-left font-medium text-muted-foreground">Agent</th>
              {toolIds.map((t) => <th key={t} title={agents.tools[t]} className="px-1 py-1.5 text-center font-mono text-[10px] font-normal text-muted-foreground">{t}</th>)}</tr></thead>
            <tbody>
              {agents.agents.map((a) => (
                <tr key={a.id} className="border-t border-border/50">
                  <td className="py-1.5 pr-3">{a.name}</td>
                  {toolIds.map((t) => {
                    const on = (s.tool_permissions[a.id] ?? []).includes(t);
                    return (
                      <td key={t} className="px-1 text-center">
                        <input type="checkbox" checked={on} className="size-3.5 accent-violet-400"
                          onChange={() => upd("tool_permissions", (v) => { const cur = new Set(v[a.id] ?? []); if (on) cur.delete(t); else cur.add(t); v[a.id] = [...cur]; return v; })} />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <div className="grid gap-5 md:grid-cols-2">
        <Section title="Retry policy" desc="Maximum attempts per task (exponential backoff 5s → 120s)." onSave={() => save("retry_policy")} saving={saving === "retry_policy"} saved={saved === "retry_policy"}>
          <div className="grid grid-cols-2 gap-2">
            {["default", ...agents.agents.map((a) => a.id)].map((k) => (
              <label key={k} className="flex items-center justify-between gap-2 text-xs">
                <span className="text-muted-foreground">{k}</span>
                <Input type="number" min={1} max={10} className="h-7 w-16 text-xs" value={s.retry_policy.max_attempts?.[k] ?? ""} placeholder={k === "default" ? "3" : "—"}
                  onChange={(e) => upd("retry_policy", (v) => { v.max_attempts ??= {}; if (e.target.value) v.max_attempts[k] = Number(e.target.value); else delete v.max_attempts[k]; return v; })} />
              </label>
            ))}
          </div>
        </Section>
        <div className="space-y-5">
          <Section title="Execution budgets" desc="Enforced by the harness before every LLM/image call." onSave={() => save("budgets")} saving={saving === "budgets"} saved={saved === "budgets"}>
            <div className="grid gap-2">
              {Object.keys(s.budgets).map((k) => (
                <label key={k} className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-mono text-muted-foreground">{k}</span>
                  <Input type="number" step="any" className="h-7 w-28 text-xs" value={s.budgets[k]} onChange={(e) => upd("budgets", (v) => ({ ...v, [k]: Number(e.target.value) }))} />
                </label>
              ))}
            </div>
          </Section>
          <Section title="Worker concurrency" desc="Parallel tasks per worker process (applied live)." onSave={() => save("worker")} saving={saving === "worker"} saved={saved === "worker"}>
            <label className="flex items-center justify-between text-xs"><span className="text-muted-foreground">tasks per worker</span>
              <Input type="number" min={1} max={32} className="h-7 w-20 text-xs" value={s.worker.concurrency} onChange={(e) => upd("worker", (v) => ({ ...v, concurrency: Number(e.target.value) }))} /></label>
            <div className="mt-2 text-[11px] text-muted-foreground">{status?.workers.length ?? 0} active worker process(es). Scale out with <code>docker compose up --scale worker=N</code>.</div>
          </Section>
        </div>
      </div>

      <Section title="Game templates" desc="Templates available to the Game Architect.">
        <div className="grid gap-2 md:grid-cols-3">
          {Object.entries(s.templates as Record<string, { enabled: boolean; status: string }>).map(([k, v]) => (
            <div key={k} className="rounded-lg border border-border/70 p-3 text-xs">
              <div className="font-mono">{k}</div>
              <div className={cn("mt-1", v.enabled ? "text-emerald-300" : "text-muted-foreground")}>{v.enabled ? "enabled" : "not yet available"} · {v.status}</div>
            </div>
          ))}
        </div>
      </Section>
    </div>
  );
}
