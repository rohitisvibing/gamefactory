"use client";
import "@xyflow/react/dist/style.css";
import { Background, BackgroundVariant, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useMemo } from "react";
import { AlertTriangle, FileBox, RotateCw, Wrench } from "lucide-react";
import type { Graph, GraphNode } from "@/lib/api";
import { fmtDuration, since } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { AgentIcon, StatusPill } from "./status";

type NodeData = { n: GraphNode; live?: string; now: number; selected: boolean; onSelect: (id: string) => void };

const BORDER: Record<string, string> = {
  running: "border-cyan-300/70 gf-running", succeeded: "border-emerald-400/35", failed: "border-rose-400/70",
  ready: "border-sky-400/50", awaiting_approval: "border-amber-400/70", pending: "border-border",
  cancelled: "border-border opacity-50", superseded: "border-border opacity-40",
};

function AgentNode({ data }: NodeProps<Node<NodeData>>) {
  const { n, live, now, selected, onSelect } = data;
  const running = n.status === "running";
  const dur = running ? since(n.started_at, now) : n.duration_s;
  const line = running ? live ?? n.latest_log : n.error ?? n.output_summary ?? n.latest_log;
  return (
    <div onClick={() => onSelect(n.id)}
      className={cn("w-[228px] cursor-pointer rounded-xl border bg-card/95 p-3 text-left shadow-xl shadow-black/30 backdrop-blur transition-all hover:-translate-y-0.5",
        BORDER[n.status] ?? "border-border", selected && "ring-2 ring-violet-400/70")}>
      <Handle type="target" position={Position.Left} className="!size-2 !border-0 !bg-zinc-500" />
      <div className="flex items-start gap-2.5">
        <div className={cn("grid size-8 shrink-0 place-items-center rounded-lg",
          running ? "bg-cyan-400/15 text-cyan-200" : n.status === "failed" ? "bg-rose-500/15 text-rose-300" :
            n.status === "succeeded" ? "bg-emerald-500/10 text-emerald-300" : "bg-muted text-muted-foreground")}>
          <AgentIcon agent={n.agent} className="size-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate text-[13px] font-medium">{n.agent_name}</span>
            <StatusPill status={n.status} />
          </div>
          <div className="truncate text-[11px] text-muted-foreground">{n.name}</div>
        </div>
      </div>
      {running && <div className="gf-shimmer mt-2 h-0.5 rounded-full" />}
      {line && (
        <div className={cn("mt-2 line-clamp-2 text-[11px] leading-snug", n.status === "failed" ? "text-rose-300" : "text-muted-foreground")}>
          {n.status === "failed" && <AlertTriangle className="mr-1 inline size-3" />}{line}
        </div>
      )}
      <div className="mt-2 flex items-center gap-3 text-[10px] text-muted-foreground">
        <span className="font-mono">{fmtDuration(dur)}</span>
        {n.artifacts.length > 0 && <span className="flex items-center gap-1"><FileBox className="size-3" />{n.artifacts.length}</span>}
        {n.tool_calls > 0 && <span className="flex items-center gap-1"><Wrench className="size-3" />{n.tool_calls}</span>}
        {n.attempt > 1 && <span className="flex items-center gap-1 text-amber-300"><RotateCw className="size-3" />attempt {n.attempt}</span>}
        {n.kind === "fix" && <span className="rounded bg-amber-500/15 px-1 text-amber-300">fix #{n.iteration}</span>}
        {n.verdict && n.agent === "qa" && (
          <span className={cn("ml-auto rounded px-1 font-medium uppercase", n.verdict === "pass" ? "bg-emerald-500/15 text-emerald-300" : "bg-rose-500/15 text-rose-300")}>{n.verdict}</span>
        )}
        {n.strategy === "deterministic" && n.agent !== "qa" && <span className="ml-auto text-sky-300/70">rule-based</span>}
        {n.strategy === "llm" && <span className="ml-auto text-violet-300/80">LLM</span>}
      </div>
      <Handle type="source" position={Position.Right} className="!size-2 !border-0 !bg-zinc-500" />
    </div>
  );
}

const nodeTypes = { agent: AgentNode };
const COL_W = 268;
const ROW_H = 138;

export function layout(graph: Graph) {
  const deps: Record<string, string[]> = {};
  graph.edges.filter((e) => !e.data_only).forEach((e) => (deps[e.target] ??= []).push(e.source));
  const depth: Record<string, number> = {};
  const byId = Object.fromEntries(graph.nodes.map((n) => [n.id, n]));
  const visit = (id: string, stack = new Set<string>()): number => {
    if (depth[id] !== undefined) return depth[id];
    if (stack.has(id)) return 0;
    stack.add(id);
    const d = Math.max(-1, ...(deps[id] ?? []).filter((x) => byId[x]).map((x) => visit(x, stack))) + 1;
    depth[id] = d;
    return d;
  };
  graph.nodes.forEach((n) => visit(n.id));
  const cols: Record<number, GraphNode[]> = {};
  graph.nodes.forEach((n) => (cols[depth[n.id]] ??= []).push(n));
  const pos: Record<string, { x: number; y: number }> = {};
  Object.entries(cols).forEach(([d, ns]) => {
    ns.sort((a, b) => a.iteration - b.iteration || a.created_at.localeCompare(b.created_at));
    ns.forEach((n, i) => (pos[n.id] = { x: Number(d) * COL_W, y: (i - (ns.length - 1) / 2) * ROW_H }));
  });
  return pos;
}

export function PipelineGraph({ graph, liveLogs, selected, onSelect }: {
  graph: Graph; liveLogs: Record<string, string>; selected: string | null; onSelect: (id: string) => void;
}) {
  const now = useNow(1000);
  const pos = useMemo(() => layout(graph), [graph]);
  const nodes: Node<NodeData>[] = useMemo(() => graph.nodes.map((n) => ({
    id: n.id, type: "agent", position: pos[n.id] ?? { x: 0, y: 0 },
    data: { n, live: liveLogs[n.id], now, selected: selected === n.id, onSelect },
  })), [graph, pos, liveLogs, now, selected, onSelect]);
  const status = Object.fromEntries(graph.nodes.map((n) => [n.id, n.status]));
  const edges: Edge[] = graph.edges.map((e) => {
    const active = status[e.target] === "running" || status[e.target] === "ready";
    const failed = status[e.source] === "failed";
    const done = status[e.source] === "succeeded";
    const color = failed ? "#fb7185" : active ? "#67e8f9" : done ? "#34d39988" : "#52525b";
    const label = e.artifacts.length ? (e.artifacts.length > 2 ? `${e.artifacts.slice(0, 2).join(", ")} +${e.artifacts.length - 2}` : e.artifacts.join(", ")) : undefined;
    return {
      id: e.id, source: e.source, target: e.target, type: "smoothstep", animated: active || !!e.data_only,
      style: { stroke: color, strokeWidth: active ? 2 : 1.25, strokeDasharray: e.data_only ? "4 4" : undefined, opacity: e.data_only ? 0.5 : 1 },
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
      label, labelStyle: { fill: "#a1a1aa", fontSize: 9 }, labelBgStyle: { fill: "#0b0d14", fillOpacity: 0.9 }, labelBgPadding: [4, 2] as [number, number],
    };
  });
  return (
    <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.06, minZoom: 0.5, maxZoom: 1 }}
      minZoom={0.2} maxZoom={1.5} nodesDraggable={false} nodesConnectable={false} proOptions={{ hideAttribution: true }}
      colorMode="dark" className="!bg-transparent">
      <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#ffffff14" />
      <Controls showInteractive={false} className="!border-border !bg-card [&>button]:!border-border [&>button]:!bg-card [&>button]:!fill-zinc-300" />
    </ReactFlow>
  );
}
