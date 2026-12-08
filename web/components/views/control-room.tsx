"use client";
import { useCallback, useMemo, useState } from "react";
import { CircleCheck, Coins, FilePlus2, ListPlus, type LucideIcon, MessageSquare, Play, Radio, Rocket, RotateCw, ScrollText, Timer, WifiOff, Wrench, Workflow, CircleX, Undo2 } from "lucide-react";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Flow } from "@/components/gf/flow";
import { useProject } from "@/components/gf/project-context";
import { TaskInspector } from "@/components/gf/task-inspector";
import { agentName } from "@/components/gf/tiles";
import type { GFEvent } from "@/lib/api";
import { fmtDuration, fmtTime, since } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const FILTERS: Record<string, (e: GFEvent) => boolean> = {
  Agents: (e) => (e.event_type.startsWith("agent.") && e.event_type !== "agent.log") || e.event_type === "orchestrator.fix_loop",
  Files: (e) => e.event_type === "artifact.created",
  Tools: (e) => e.event_type === "tool.called",
  Log: (e) => e.event_type === "agent.log" || e.event_type === "agent.progress",
  Everything: () => true,
};

const ICONS: Record<string, LucideIcon> = { "artifact.created": FilePlus2, "tool.called": Wrench, "agent.started": Play, "agent.completed": CircleCheck,
  "agent.failed": CircleX, "agent.retrying": RotateCw, "task.created": ListPlus, "task.ready": ListPlus, "orchestrator.fix_loop": Undo2, "orchestrator.plan_expanded": Workflow, "release.deployed": Rocket };

function line(e: GFEvent): string {
  const p = e.payload ?? {};
  switch (e.event_type) {
    case "artifact.created": return `Saved ${p.name}, version ${p.version}`;
    case "tool.called": return `${p.tool}${p.status === "ok" ? "" : ` ${p.status}`}, ${fmtDuration((p.duration_ms ?? 0) / 1000)}`;
    case "agent.log": case "agent.progress": return p.message;
    case "agent.started": return `Started${p.attempt > 1 ? `, attempt ${p.attempt}` : ""}`;
    case "agent.completed": return p.message || "Finished";
    case "agent.failed": return `Failed: ${p.error}`;
    case "agent.retrying": return `Trying again: ${p.error ?? p.reason ?? ""}`;
    case "task.created": return `Added: ${p.name}`;
    case "task.ready": return `Queued: ${p.name}`;
    case "orchestrator.fix_loop": return p.exhausted ? "No repair rounds left" : `Repair ${p.iteration}: ${p.bugs} sent to ${p.owners?.map((o: string) => agentName(o)).join(", ") || "Assembly"}`;
    case "orchestrator.plan_expanded": return `Planned ${p.tasks} tasks`;
    case "project.status_changed": return `Game ${p.status}`;
    case "release.deployed": return `Released to ${p.provider}: ${p.status}`;
    default: return e.event_type;
  }
}

export function ControlRoom() {
  const { id, project: p, graph, events, liveLogs, connected, subscribe } = useProject();
  const [selected, setSelected] = useState<string | null>(null);
  const [filter, setFilter] = useState("Agents");
  const now = useNow(1000);
  const onSelect = useCallback((t: string) => setSelected(t), []);
  const shown = useMemo(() => events.filter(FILTERS[filter]).slice(-300).reverse(), [events, filter]);
  if (!p || !graph) return null;
  const elapsed = p.started_at ? (p.completed_at ? p.duration_s : since(p.started_at, now)) : null;

  const busy = graph.nodes.filter((n) => n.status === "running");
  const live = ["queued", "running", "awaiting_approval"].includes(p.status);
  return (
    <div className="pb-24">
      <div className="grid bg-card lg:h-[max(38rem,calc(100vh-13rem))] lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section className="flex min-h-0 min-w-0 flex-col px-6 pt-6 pb-4 md:px-8" aria-label="Agents">
          <div className="mb-8 flex flex-wrap items-center justify-between gap-x-8 gap-y-2">
            <p className="flex min-w-0 items-center gap-2 font-semibold" role="status">
              {live ? <Radio className="size-5 shrink-0" /> : <CircleCheck className="size-5 shrink-0" />}
              {busy.length ? `${busy.map((n) => agentName(n.agent, n.agent_name)).join(" and ")} working` : p.status === "awaiting_approval" ? "Waiting for your approval" : live ? "Waiting for a free worker" : p.status === "completed" ? "Finished" : p.status === "failed" ? "Failed" : "Stopped"}
            </p>
            <p className="flex items-center gap-6 text-muted-foreground tabular-nums">
              {elapsed !== null && <span className="flex items-center gap-1.5"><Timer className="size-4" />{fmtDuration(elapsed)}</span>}
              <span className="flex items-center gap-1.5" title="Estimated cost"><Coins className="size-4" />${(p.cost_usd ?? 0).toFixed(2)}</span>
            </p>
          </div>
          <div className="h-[34rem] min-h-0 lg:h-auto lg:flex-1"><Flow graph={graph} liveLogs={liveLogs} now={now} selected={selected} onSelect={onSelect} /></div>
        </section>
        <section className="flex h-[36rem] min-h-0 flex-col bg-secondary px-6 pt-6 lg:h-auto" aria-labelledby="log">
          <div className="flex items-center justify-between gap-4">
            <h2 id="log" className="flex items-center gap-2 font-semibold"><ScrollText className="size-5" />Log</h2>
            <span className="flex items-center gap-1.5 text-sm">{connected ? <><Radio className="size-4" />Live</> : <><WifiOff className="size-4" />Reconnecting</>}</span>
          </div>
          <div role="group" aria-label="Show" className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {Object.keys(FILTERS).map((f) => <button key={f} aria-pressed={filter === f} className={filter === f ? "font-semibold" : "link"} onClick={() => setFilter(f)}>{f}</button>)}
          </div>
          <ol className="mt-5 min-h-0 flex-1 space-y-4 overflow-y-auto pb-6" tabIndex={0} aria-label="Events">
            {shown.map((e) => { const I = ICONS[e.event_type] ?? MessageSquare; const bad = e.event_type === "agent.failed" || e.payload?.level === "error"; return (
              <li key={e.seq}><button disabled={!e.task_id} className="grid w-full grid-cols-[1.25rem_1fr] gap-x-3 text-left text-sm leading-snug" onClick={() => setSelected(e.task_id)}>
                <I className={cn("mt-0.5 size-4", bad && "text-destructive")} aria-hidden />
                <span className="min-w-0"><span className="flex justify-between gap-3"><span className="font-semibold">{e.agent_id ? agentName(e.agent_id, "Factory") : "Factory"}</span><span className="tabular-nums">{fmtTime(e.timestamp)}</span></span>
                  <span className={cn("block break-words", bad && "text-destructive")}>{line(e)}</span></span>
              </button></li>); })}
            {!shown.length && <li className="text-sm">Nothing yet.</li>}
          </ol>
        </section>
      </div>
      <p className="page mt-16 max-w-none text-xl leading-snug"><span className="block max-w-[72ch]">{p.request}</span></p>
      <Sheet open={!!selected} onOpenChange={(o: boolean) => !o && setSelected(null)}>
        <SheetContent side="right" className="w-full p-0 data-[side=right]:w-full data-[side=right]:sm:max-w-2xl">
          <SheetTitle className="sr-only">Agent’s work</SheetTitle>
          {selected && <TaskInspector key={selected} projectId={id} taskId={selected} subscribe={subscribe} />}
        </SheetContent>
      </Sheet>
    </div>
  );
}
