"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Bug, File, RotateCw, Wrench } from "lucide-react";
import type { Graph, GraphNode } from "@/lib/api";
import { fmtDuration, since } from "@/lib/format";
import { Bot, slotOf } from "./bot";
import { agentName, toState } from "./tiles";

const COL = 156, ROW = 256, NODE = 132, BOT = 104, GAP = 64;
type Placed = { n: GraphNode; x: number; y: number };
type Line = { id: string; from: Placed; to: Placed; files: string[]; back?: boolean };

/** First build on top, each repair below it. Columns follow the stored dependencies; nothing here is simulated. */
function place(graph: Graph) {
  const last = Math.max(0, ...graph.nodes.filter((n) => n.kind === "fix").map((n) => n.iteration));
  const roundOf = (n: GraphNode) => (n.kind === "fix" ? n.iteration : n.agent === "release" ? last : 0);
  const real = graph.edges.filter((e) => !e.data_only);
  const at = new Map<string, Placed>(), rounds: { r: number; y: number }[] = [], lines: Line[] = [];
  let top = 0, width = 0;
  for (let r = 0; r <= last; r++) {
    const mine = graph.nodes.filter((n) => roundOf(n) === r).sort((a, b) => slotOf(a.agent) - slotOf(b.agent));
    if (!mine.length) continue;
    const ids = new Set(mine.map((n) => n.id)), deps = real.filter((e) => ids.has(e.source) && ids.has(e.target)), depth = new Map<string, number>();
    const visit = (id: string, seen: string[] = []): number => {
      if (depth.has(id)) return depth.get(id)!;
      if (seen.includes(id)) return 0;
      const d = Math.max(-1, ...deps.filter((e) => e.target === id).map((e) => visit(e.source, [...seen, id]))) + 1;
      depth.set(id, d);
      return d;
    };
    mine.forEach((n) => visit(n.id));
    const cols: GraphNode[][] = [];
    mine.forEach((n) => (cols[depth.get(n.id)!] ??= []).push(n));
    const rows = Math.max(...cols.map((c) => c?.length ?? 0));
    if (r > 0) { rounds.push({ r, y: top }); top += 40; }
    cols.forEach((c, x) => c?.forEach((n, i) => at.set(n.id, { n, x: x * COL, y: top + (i + (rows - c.length) / 2) * ROW })));
    width = Math.max(width, (cols.length - 1) * COL + NODE);
    deps.forEach((e) => lines.push({ id: e.id, from: at.get(e.source)!, to: at.get(e.target)!, files: e.artifacts }));
    mine.filter((n) => n.kind === "fix" && n.fix_of && at.has(n.fix_of) && !deps.some((e) => e.target === n.id))
      .forEach((n) => lines.push({ id: `back-${n.id}`, from: at.get(n.fix_of!)!, to: at.get(n.id)!, files: [], back: true }));
    top += rows * ROW + (r < last ? GAP : 0);
  }
  return { nodes: [...at.values()], lines, rounds, width, height: top };
}

function pathOf(l: Line) {
  const y1 = l.from.y + BOT / 2, y2 = l.to.y + BOT / 2, mx = (NODE - BOT) / 2;
  if (!l.back) {
    const x1 = l.from.x + NODE - mx + 6, x2 = l.to.x + mx - 10, m = x2 - 22, r = Math.min(10, Math.abs(y2 - y1) / 2), s = Math.sign(y2 - y1);
    return y1 === y2 ? `M${x1} ${y1}H${x2}` : `M${x1} ${y1}H${m - r}Q${m} ${y1} ${m} ${y1 + s * r}V${y2 - s * r}Q${m} ${y2} ${m + r} ${y2}H${x2}`;
  }
  const x1 = l.from.x + NODE + 4, x2 = l.to.x + NODE / 2, gap = l.to.y - 46;
  return `M${l.from.x + NODE - mx + 6} ${y1}H${x1 - 10}Q${x1} ${y1} ${x1} ${y1 + 10}V${gap - 10}Q${x1} ${gap} ${x1 - 10} ${gap}H${x2 + 10}Q${x2} ${gap} ${x2} ${gap + 10}V${l.to.y - 8}`;
}

export function Flow({ graph, liveLogs, now, selected, onSelect }: {
  graph: Graph; liveLogs: Record<string, string>; now: number; selected: string | null; onSelect: (id: string) => void;
}) {
  const { nodes, lines, rounds, width, height } = useMemo(() => place(graph), [graph]);
  const [hot, setHot] = useState<string | null>(null);
  const [scale, setScale] = useState(1);
  const box = useRef<HTMLDivElement>(null);
  const working = nodes.find((p) => p.n.status === "running")?.n.id;
  const on = hot ?? selected;

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setScale(Math.max(0.86, Math.min(1.3, (e.contentRect.width - 8) / width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [width]);
  // Keep the agent that is working in view as the run moves on.
  useEffect(() => {
    const el = box.current, n = working && el?.querySelector<HTMLElement>(`[data-node="${working}"]`);
    if (!el || !n) return;
    const a = el.getBoundingClientRect(), b = n.getBoundingClientRect();
    if (b.bottom > a.bottom || b.top < a.top || b.right > a.right || b.left < a.left)
      el.scrollTo({ left: el.scrollLeft + b.left - a.left - 40, top: el.scrollTop + b.top - a.top - 40, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [working, scale]);

  return (
    <div ref={box} className="flex h-full overflow-auto" tabIndex={0} role="region" aria-label="Workflow">
      <div className="m-auto shrink-0" style={{ width: width * scale + 8, height: height * scale + 24 }}>
        <div className="relative origin-top-left" style={{ width, height, transform: `scale(${scale})` }}>
          <svg className="absolute inset-0 overflow-visible" width={width} height={height} aria-hidden fill="none">
            <defs>{[["idle", "#a9b7ac"], ["lit", "#17332b"], ["live", "#b97f00"], ["back", "#a12f23"]].map(([k, c]) => (
              <marker key={k} id={`tip-${k}`} viewBox="0 0 8 8" refX="6" refY="4" markerWidth="9" markerHeight="9" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 8 4 0 8z" fill={c} /></marker>))}</defs>
            {lines.map((l) => {
              const live = l.to.n.status === "running", lit = on === l.from.n.id || on === l.to.n.id, skipped = ["superseded", "cancelled"].includes(l.to.n.status);
              const kind = l.back ? "back" : live ? "live" : lit ? "lit" : "idle", d = pathOf(l);
              return (
                <g key={l.id} opacity={skipped ? 0.4 : 1}>
                  <path d={d} stroke={{ back: "#a12f23", live: "#b97f00", lit: "#17332b", idle: "#a9b7ac" }[kind]} strokeWidth={kind === "idle" ? 1.5 : 2} strokeDasharray={l.back ? "5 5" : undefined} markerEnd={`url(#tip-${kind})`} />
                  {live && <g className="packet" style={{ offsetPath: `path("${d}")` }}><File x={-9} y={-9} width={18} height={18} fill="#f5f8f4" color="#17332b" strokeWidth={1.8} /></g>}
                  {l.back && <g transform={`translate(${l.from.x + NODE + 4} ${l.from.y + BOT + 24})`}><circle r="13" fill="#f5f8f4" /><Bug x={-9} y={-9} width={18} height={18} color="#a12f23" /></g>}
                </g>
              );
            })}
          </svg>
          {lines.filter((l) => l.files.length && !l.back && on === l.from.n.id).map((l) => (
            <span key={l.id} className="pointer-events-none absolute z-10 flex max-w-52 items-center gap-1.5 rounded bg-foreground px-2 py-1 text-sm whitespace-nowrap text-background" style={{ left: l.to.x - 20, top: l.to.y - 14 }}>
              <File className="size-3.5 shrink-0" /><span className="truncate">{l.files[0]}</span>{l.files.length > 1 && <span>+{l.files.length - 1}</span>}</span>
          ))}
          {rounds.map(({ r, y }) => <h3 key={r} className="absolute left-0 flex items-center gap-2 font-semibold" style={{ top: y - 34 }}><Wrench className="size-4" />Repair {r}</h3>)}
          {nodes.map(({ n, x, y }) => {
            const state = toState(n.status), skipped = ["superseded", "cancelled"].includes(n.status), back = n.verdict === "fail" || n.verdict === "build_failed";
            const time = n.status === "running" ? since(n.started_at, now) : n.duration_s;
            const text = n.status === "running" ? liveLogs[n.id] ?? n.latest_log ?? "Starting" : skipped ? "Skipped" : n.status === "awaiting_approval" ? "Needs your approval" : state === "failed" ? n.error : back ? "Sent back" : null;
            return (
              <button key={n.id} data-node={n.id} aria-pressed={selected === n.id} onClick={() => onSelect(n.id)} onMouseEnter={() => setHot(n.id)} onMouseLeave={() => setHot(null)} onFocus={() => setHot(n.id)} onBlur={() => setHot(null)}
                className="absolute flex flex-col items-center rounded text-center" style={{ left: x, top: y, width: NODE, opacity: skipped ? 0.4 : 1 }}>
                <span className="relative"><Bot agent={n.agent} state={skipped ? "waiting" : state} size={BOT} />
                  {n.attempt > 1 && <span className="absolute -right-4 bottom-0 flex items-center gap-0.5 text-sm" title={`Attempt ${n.attempt}`}><RotateCw className="size-3.5" />{n.attempt}</span>}</span>
                <span className="mt-2 text-lg leading-tight font-semibold">{agentName(n.agent, n.agent_name)}</span>
                {text && <span className={`mt-0.5 line-clamp-2 text-base leading-tight ${state === "failed" || back ? "text-destructive" : n.status === "running" ? "text-foreground" : "text-muted-foreground"}`}>{text}</span>}
                {(time !== null || n.tool_calls > 0) && !skipped && n.status !== "pending" && <span className="mt-1 flex items-center gap-2 text-base whitespace-nowrap text-muted-foreground tabular-nums">
                  {time !== null && <span>{fmtDuration(time)}</span>}
                  {n.artifacts.length > 0 && <span className="flex items-center gap-0.5" title={`${n.artifacts.length} files`}><File className="size-3.5" />{n.artifacts.length}</span>}
                  {n.tool_calls > 0 && <span className="flex items-center gap-0.5" title={`${n.tool_calls} tool calls`}><Wrench className="size-3.5" />{n.tool_calls}</span>}</span>}
                <span className="sr-only">{n.status}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
