"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, CheckCircle2, Clock, Gauge, Layers, Plus, XCircle, Zap } from "lucide-react";
import { api, type Dashboard, type GFEvent, type Project } from "@/lib/api";
import { useEventStream } from "@/lib/sse";
import { ago, fmtDuration } from "@/lib/format";
import { AgentIcon, StatusPill } from "@/components/gf/status";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

function Stat({ icon: Icon, label, value, hint, accent }: { icon: any; label: string; value: React.ReactNode; hint?: string; accent?: string }) {
  return (
    <div className="rounded-xl border border-border bg-card/60 p-4">
      <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider text-muted-foreground">
        <Icon className={cn("size-3.5", accent)} />{label}
      </div>
      <div className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">{value}</div>
      {hint && <div className="mt-0.5 text-[11px] text-muted-foreground">{hint}</div>}
    </div>
  );
}

function describe(e: GFEvent): string {
  const p = e.payload || {};
  switch (e.event_type) {
    case "project.created": return `New project “${p.title}”`;
    case "project.status_changed": return `Project ${p.status}${p.error ? `: ${p.error}` : ""}`;
    case "agent.started": return `${p.name} started${p.attempt > 1 ? ` (attempt ${p.attempt})` : ""}`;
    case "agent.completed": return p.message || `${p.name} completed`;
    case "agent.failed": return `${p.name} failed: ${p.error}`;
    case "agent.retrying": return `retrying ${p.name ?? ""} in ${p.retry_in_s ?? "?"}s`;
    case "artifact.created": return `published ${p.name} v${p.version}`;
    case "orchestrator.fix_loop": return p.exhausted ? "fix loop exhausted" : `fix loop #${p.iteration}: routed ${p.bugs} bug(s) to ${p.owners?.join(", ") || "assembly"}`;
    case "release.deployed": return `${p.provider}: ${p.status}${p.is_public ? " (public)" : ""}`;
    case "orchestrator.plan_expanded": return `production plan expanded into ${p.tasks} tasks`;
    default: return e.event_type;
  }
}

const SHOWN = new Set(["project.created", "project.status_changed", "agent.started", "agent.completed", "agent.failed",
  "agent.retrying", "orchestrator.fix_loop", "release.deployed", "orchestrator.plan_expanded"]);

export function DashboardView() {
  const [dash, setDash] = useState<Dashboard | null>(null);
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [events, setEvents] = useState<GFEvent[]>([]);
  const [titles, setTitles] = useState<Record<string, string>>({});
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(() => {
    api<Dashboard>("/api/dashboard").then(setDash).catch(() => {});
    api<Project[]>("/api/projects?limit=60").then((ps) => {
      setProjects(ps);
      setTitles(Object.fromEntries(ps.map((p) => [p.id, p.title])));
    }).catch(() => setProjects([]));
  }, []);

  useEffect(() => {
    load();
    api<GFEvent[]>("/api/events?limit=200").then((evs) => setEvents(evs.filter((e) => SHOWN.has(e.event_type)).slice(0, 40)));
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);

  const live = useEventStream(null, (e) => {
    if (SHOWN.has(e.event_type)) setEvents((prev) => [e, ...prev].slice(0, 40));
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(load, 400);
  });

  const maxBusy = Math.max(1, ...(dash?.agents.map((a) => a.busy_seconds) ?? [1]));

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Factory floor</h1>
          <p className="text-sm text-muted-foreground">Every number below is read from persisted production state.</p>
        </div>
        <Link href="/new" className={cn(buttonVariants({ size: "lg" }), "gf-glow gap-2")}>
          <Plus className="size-4" /> Create new game
        </Link>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <Stat icon={Layers} label="Projects" value={dash?.projects_total ?? "—"} hint={`${dash?.artifacts_total ?? 0} artifacts`} />
        <Stat icon={Activity} label="Active jobs" value={dash?.active_jobs ?? "—"} accent="text-cyan-300" hint={`${dash?.running_tasks ?? 0} tasks running`} />
        <Stat icon={CheckCircle2} label="Completed" value={dash?.completed ?? "—"} accent="text-emerald-400" />
        <Stat icon={XCircle} label="Failed" value={dash?.failed ?? "—"} accent="text-rose-400" />
        <Stat icon={Clock} label="Avg build time" value={fmtDuration(dash?.avg_generation_seconds)} hint="request → release" />
        <Stat icon={Gauge} label="Utilization" value={dash ? `${Math.round(dash.utilization * 100)}%` : "—"}
          hint={`${dash?.running_tasks ?? 0}/${dash?.worker_capacity ?? 0} worker slots`} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <section className="rounded-xl border border-border bg-card/40">
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <h2 className="text-sm font-medium">Production jobs</h2>
            <span className="text-[11px] text-muted-foreground">{projects?.length ?? 0} shown</span>
          </div>
          <div className="divide-y divide-border">
            {projects === null && <div className="p-6 text-sm text-muted-foreground">Loading…</div>}
            {projects?.length === 0 && (
              <div className="p-10 text-center">
                <p className="text-sm text-muted-foreground">No games in production yet.</p>
                <Link href="/new" className={cn(buttonVariants({ variant: "outline" }), "mt-3")}>Submit your first request</Link>
              </div>
            )}
            {projects?.map((p) => {
              const total = Object.values(p.task_counts).reduce((a, b) => a + b, 0);
              const done = (p.task_counts.succeeded ?? 0) + (p.task_counts.superseded ?? 0);
              return (
                <Link key={p.id} href={`/projects/${p.id}`} className="grid grid-cols-[1fr_auto] items-center gap-3 px-4 py-3 transition-colors hover:bg-accent/40">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm font-medium">{p.title}</span>
                      <StatusPill status={p.status} />
                      {p.fix_iteration > 0 && <span className="text-[10px] text-amber-300/80">{p.fix_iteration} fix loop{p.fix_iteration > 1 ? "s" : ""}</span>}
                    </div>
                    <div className="mt-0.5 truncate text-xs text-muted-foreground">{p.request}</div>
                    <div className="mt-2 h-1 w-full overflow-hidden rounded-full bg-muted">
                      <div className={cn("h-full rounded-full transition-all", p.status === "failed" ? "bg-rose-400/70" : "bg-gradient-to-r from-violet-400 to-cyan-300")}
                        style={{ width: `${total ? (done / total) * 100 : 0}%` }} />
                    </div>
                  </div>
                  <div className="text-right text-[11px] text-muted-foreground">
                    <div>{ago(p.created_at)}</div>
                    <div className="font-mono">{done}/{total} tasks</div>
                    {p.duration_s && <div>{fmtDuration(p.duration_s)}</div>}
                  </div>
                </Link>
              );
            })}
          </div>
        </section>

        <div className="space-y-6">
          <section className="rounded-xl border border-border bg-card/40 p-4">
            <h2 className="mb-3 text-sm font-medium">Agent utilization</h2>
            <div className="space-y-2">
              {dash?.agents.map((a) => (
                <div key={a.agent} className="grid grid-cols-[18px_1fr_auto] items-center gap-2 text-xs">
                  <AgentIcon agent={a.agent} className={cn("size-3.5", a.running ? "text-cyan-300" : "text-muted-foreground")} />
                  <div>
                    <div className="flex justify-between"><span>{a.name}</span>{a.running > 0 && <span className="text-cyan-300">● {a.running}</span>}</div>
                    <div className="mt-1 h-1 rounded-full bg-muted">
                      <div className="h-full rounded-full bg-violet-400/70" style={{ width: `${(a.busy_seconds / maxBusy) * 100}%` }} />
                    </div>
                  </div>
                  <span className="w-16 text-right font-mono text-[11px] text-muted-foreground">{a.succeeded}✓ {a.failed ? `${a.failed}✗` : ""}</span>
                </div>
              ))}
            </div>
          </section>
          <section className="rounded-xl border border-border bg-card/40">
            <div className="flex items-center justify-between border-b border-border px-4 py-3">
              <h2 className="text-sm font-medium">Live activity</h2>
              <span className={cn("flex items-center gap-1.5 text-[11px]", live ? "text-emerald-300" : "text-muted-foreground")}>
                <Zap className="size-3" />{live ? "streaming" : "connecting"}
              </span>
            </div>
            <div className="gf-scroll max-h-[420px] overflow-y-auto">
              {events.map((e) => (
                <Link key={e.seq} href={e.project_id ? `/projects/${e.project_id}` : "#"} className="flex gap-2.5 border-b border-border/50 px-4 py-2 text-xs hover:bg-accent/30">
                  <AgentIcon agent={e.agent_id ?? ""} className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                  <div className="min-w-0">
                    <div className={cn("line-clamp-2", e.event_type === "agent.failed" && "text-rose-300", e.event_type === "orchestrator.fix_loop" && "text-amber-300")}>{describe(e)}</div>
                    <div className="mt-0.5 text-[10px] text-muted-foreground">{titles[e.project_id ?? ""] ?? e.project_id} · {ago(e.timestamp)}</div>
                  </div>
                </Link>
              ))}
              {events.length === 0 && <div className="p-4 text-xs text-muted-foreground">No activity yet.</div>}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
