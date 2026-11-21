"use client";
import { useCallback, useMemo, useState } from "react";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { PipelineGraph } from "@/components/gf/pipeline-graph";
import { useProject } from "@/components/gf/project-context";
import { TaskInspector } from "@/components/gf/task-inspector";
import { AgentIcon } from "@/components/gf/status";
import type { GFEvent } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import { cn } from "@/lib/utils";

const FILTERS = { all: () => true, agents: (e: GFEvent) => e.event_type.startsWith("agent.") && e.event_type !== "agent.log",
  artifacts: (e: GFEvent) => e.event_type === "artifact.created", tools: (e: GFEvent) => e.event_type === "tool.called",
  logs: (e: GFEvent) => e.event_type === "agent.log" || e.event_type === "agent.progress" } as const;

function line(e: GFEvent): string {
  const p = e.payload ?? {};
  switch (e.event_type) {
    case "artifact.created": return `↳ ${p.name} v${p.version} (${p.provenance})`;
    case "tool.called": return `⚙ ${p.tool} ${p.status} ${p.duration_ms}ms`;
    case "agent.log": case "agent.progress": return p.message;
    case "agent.started": return `▶ ${p.name}${p.attempt > 1 ? ` (attempt ${p.attempt})` : ""}`;
    case "agent.completed": return `✓ ${p.message || p.name}`;
    case "agent.failed": return `✗ ${p.name}: ${p.error}`;
    case "agent.retrying": return `↻ retry in ${p.retry_in_s}s: ${p.error ?? p.reason ?? ""}`;
    case "task.created": return `+ task ${p.name}${p.kind === "fix" ? ` [fix #${p.iteration}]` : ""}`;
    case "task.ready": return `queued ${p.name}`;
    case "orchestrator.fix_loop": return p.exhausted ? "fix loop exhausted" : `fix loop #${p.iteration}: ${p.bugs} bug(s) → ${p.owners?.join(", ") || "assembly"}`;
    case "orchestrator.plan_expanded": return `plan expanded: ${p.tasks} tasks`;
    case "project.status_changed": return `project ${p.status}`;
    case "release.deployed": return `deploy ${p.provider}: ${p.status} ${p.url ?? ""}`;
    default: return e.event_type;
  }
}

export function ControlRoom() {
  const { id, graph, events, liveLogs, subscribe } = useProject();
  const [selected, setSelected] = useState<string | null>(null);
  const [filter, setFilter] = useState<keyof typeof FILTERS>("agents");
  const onSelect = useCallback((tid: string) => setSelected(tid), []);
  const shown = useMemo(() => events.filter(FILTERS[filter]).slice(-300).reverse(), [events, filter]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    graph?.nodes.forEach((n) => (c[n.status] = (c[n.status] ?? 0) + 1));
    return c;
  }, [graph]);

  return (
    <div className="grid h-[calc(100vh-9.5rem)] grid-cols-1 lg:grid-cols-[1fr_330px]">
      <div className="gf-grid-bg relative min-h-[520px] border-r border-border">
        <div className="absolute left-4 top-3 z-10 flex flex-wrap gap-2 text-[11px] text-muted-foreground">
          {Object.entries(counts).map(([k, v]) => <span key={k} className="rounded-md border border-border bg-card/80 px-2 py-0.5">{k} <b className="text-foreground">{v}</b></span>)}
          <span className="rounded-md border border-border bg-card/80 px-2 py-0.5">click a node to inspect</span>
        </div>
        {graph ? <PipelineGraph graph={graph} liveLogs={liveLogs} selected={selected} onSelect={onSelect} />
          : <div className="p-6 text-sm text-muted-foreground">Loading pipeline…</div>}
      </div>
      <aside className="flex min-h-0 flex-col">
        <div className="flex items-center gap-1 border-b border-border p-2">
          {(Object.keys(FILTERS) as (keyof typeof FILTERS)[]).map((f) => (
            <button key={f} onClick={() => setFilter(f)} className={cn("rounded-md px-2 py-1 text-[11px] capitalize",
              filter === f ? "bg-accent text-foreground" : "text-muted-foreground hover:text-foreground")}>{f}</button>
          ))}
          <span className="ml-auto pr-1 text-[10px] text-muted-foreground">{events.length} events</span>
        </div>
        <div className="gf-scroll min-h-0 flex-1 overflow-y-auto font-mono text-[11px]">
          {shown.map((e) => (
            <button key={e.seq} onClick={() => e.task_id && setSelected(e.task_id)}
              className="flex w-full gap-2 border-b border-border/40 px-3 py-1.5 text-left hover:bg-accent/30">
              <span className="shrink-0 text-zinc-600">{fmtTime(e.timestamp)}</span>
              <AgentIcon agent={e.agent_id ?? ""} className="mt-0.5 size-3 shrink-0 text-muted-foreground" />
              <span className={cn("min-w-0 break-words", e.event_type === "agent.failed" && "text-rose-300",
                e.event_type === "agent.completed" && "text-emerald-300/90", e.event_type === "orchestrator.fix_loop" && "text-amber-300",
                e.event_type === "artifact.created" && "text-violet-300/90")}>{line(e)}</span>
            </button>
          ))}
        </div>
      </aside>
      <Sheet open={!!selected} onOpenChange={(o: boolean) => !o && setSelected(null)}>
        <SheetContent side="right" className="w-full p-0 sm:max-w-xl data-[side=right]:sm:max-w-xl">
          <SheetTitle className="sr-only">Task inspector</SheetTitle>
          {selected && <TaskInspector key={selected} projectId={id} taskId={selected} subscribe={subscribe} />}
        </SheetContent>
      </Sheet>
    </div>
  );
}
