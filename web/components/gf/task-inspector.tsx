"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ChevronRight, Download, ExternalLink, RotateCw } from "lucide-react";
import { api, contentUrl, type Artifact, type GFEvent, type TaskDetail } from "@/lib/api";
import { fmtBytes, fmtDuration, fmtTime, since } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";
import { JsonView } from "./json-view";
import { AgentIcon, ProvenanceBadge, StatusPill } from "./status";

function KV({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b border-border/50 py-1.5 text-xs">
      <span className="text-muted-foreground">{k}</span><span className="text-right font-mono">{v}</span>
    </div>
  );
}

function ArtifactRow({ a, projectId }: { a: Artifact; projectId: string }) {
  return (
    <div className="flex items-center gap-2 rounded-md border border-border/60 px-2.5 py-1.5 text-xs">
      {a.content_type.startsWith("image/") && <img src={contentUrl(a.id)} alt="" className="size-7 rounded bg-black/40 object-contain" />}
      <Link href={`/projects/${projectId}/artifacts?a=${a.id}`} className="min-w-0 flex-1 truncate hover:underline">{a.name}</Link>
      <span className="text-muted-foreground">v{a.version}</span>
      <ProvenanceBadge provenance={a.provenance} />
      {a.validation_status !== "valid" && <span className="text-[10px] text-amber-300">{a.validation_status}</span>}
      <span className="w-14 text-right text-muted-foreground">{fmtBytes(a.size)}</span>
      <a href={contentUrl(a.id, true)} className="text-muted-foreground hover:text-foreground"><Download className="size-3.5" /></a>
    </div>
  );
}

export function TaskInspector({ projectId, taskId, subscribe, full = false }: {
  projectId: string; taskId: string; subscribe?: (fn: (e: GFEvent) => void) => () => void; full?: boolean;
}) {
  const [t, setT] = useState<TaskDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const now = useNow(1000);
  const load = useCallback(() => {
    api<TaskDetail>(`/api/projects/${projectId}/tasks/${taskId}`).then(setT).catch((e) => setErr(e.message));
  }, [projectId, taskId]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!subscribe) return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const unsub = subscribe((e) => {
      if (e.task_id !== taskId) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(load, 300);
    });
    return () => { unsub(); if (timer) clearTimeout(timer); };
  }, [subscribe, taskId, load]);

  if (err) return <div className="p-4 text-sm text-rose-300">{err}</div>;
  if (!t) return <div className="p-4 text-sm text-muted-foreground">Loading task…</div>;
  const dur = t.status === "running" ? since(t.started_at, now) : t.duration_s;
  const retry = async () => { await api(`/api/projects/${projectId}/tasks/${taskId}/retry`, { method: "POST" }); load(); };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-b border-border p-4">
        <div className="flex items-center gap-2.5">
          <div className="grid size-9 place-items-center rounded-lg bg-muted"><AgentIcon agent={t.agent} className="size-4.5" /></div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2"><span className="font-medium">{t.agent_name}</span><StatusPill status={t.status} />
              {t.kind === "fix" && <span className="rounded bg-amber-500/15 px-1.5 text-[10px] text-amber-300">fix iteration {t.iteration}</span>}</div>
            <div className="truncate text-xs text-muted-foreground">{t.name}</div>
          </div>
          {!full && <Link href={`/projects/${projectId}/tasks/${taskId}`} className="mr-8 text-muted-foreground hover:text-foreground" title="Open full inspector"><ExternalLink className="size-4" /></Link>}
        </div>
        {t.output?.summary && <p className="mt-3 text-[13px]">{t.output.summary}</p>}
        {t.error && (
          <div className="mt-3 rounded-md border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-200">
            <AlertTriangle className="mr-1 inline size-3.5" />{t.error}
            {t.status === "failed" && <Button size="xs" variant="outline" className="ml-2 gap-1" onClick={retry}><RotateCw className="size-3" />Retry</Button>}
          </div>
        )}
      </div>
      <Tabs defaultValue="overview" className="min-h-0 flex-1 gap-0">
        <TabsList variant="line" className="w-full justify-start border-b border-border px-3">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="input">Input ({t.input_artifacts.length})</TabsTrigger>
          <TabsTrigger value="output">Output ({t.artifacts.length})</TabsTrigger>
          <TabsTrigger value="tools">Tool calls ({t.tool_calls.length})</TabsTrigger>
          <TabsTrigger value="logs">Logs ({t.logs.length})</TabsTrigger>
        </TabsList>
        <div className="gf-scroll min-h-0 flex-1 overflow-y-auto p-4">
          <TabsContent value="overview" className="space-y-4">
            <div>
              <KV k="Duration" v={fmtDuration(dur)} />
              <KV k="Attempt" v={`${t.attempt} / ${t.max_attempts}`} />
              <KV k="Strategy" v={t.output?.strategy ?? "—"} />
              <KV k="Stage" v={t.stage} />
              <KV k="Worker" v={t.worker_id ?? "—"} />
              <KV k="Started" v={fmtTime(t.started_at)} />
              <KV k="Finished" v={fmtTime(t.finished_at)} />
              <KV k="Timeout" v={`${t.timeout_seconds}s`} />
              <KV k="Tokens (in / out)" v={`${t.tokens_in.toLocaleString()} / ${t.tokens_out.toLocaleString()}`} />
              <KV k="Estimated cost" v={`$${t.cost_usd.toFixed(4)}`} />
              {t.output?.verdict && <KV k="Verdict" v={t.output.verdict} />}
            </div>
            {t.error_history.length > 0 && (
              <div>
                <div className="mb-1.5 text-xs font-medium">Retry history</div>
                {t.error_history.map((h, i) => (
                  <div key={i} className="mb-1 rounded border border-border/60 p-2 text-[11px]"><span className="text-muted-foreground">attempt {h.attempt} · {fmtTime(h.at)}</span><div className="mt-0.5 text-rose-300/90">{h.error}</div></div>
                ))}
              </div>
            )}
            {t.output?.bugs?.length > 0 && (
              <div>
                <div className="mb-1.5 text-xs font-medium">Bugs routed by orchestrator</div>
                {t.output.bugs.map((b: any) => (
                  <div key={b.id} className="mb-1 rounded border border-rose-500/20 p-2 text-[11px]">
                    <div className="flex gap-2"><span className="font-mono text-rose-300">{b.severity}</span><span>{b.title}</span><span className="ml-auto text-muted-foreground">→ {b.owner_agent}</span></div>
                    <div className="mt-0.5 line-clamp-3 text-muted-foreground">{b.details}</div>
                  </div>
                ))}
              </div>
            )}
            {t.input?.bugs?.length > 0 && (
              <div>
                <div className="mb-1.5 text-xs font-medium">Bugs assigned to this fix task</div>
                <JsonView data={t.input.bugs} className="max-h-64" />
              </div>
            )}
          </TabsContent>
          <TabsContent value="input" className="space-y-2">
            {t.input_artifacts.length === 0 && <p className="text-xs text-muted-foreground">No artifact inputs resolved yet.</p>}
            {t.input_artifacts.map((a) => <ArtifactRow key={a.id} a={a} projectId={projectId} />)}
            <div className="pt-2 text-xs font-medium">Task input</div>
            <JsonView data={Object.fromEntries(Object.entries(t.input).filter(([k]) => k !== "resolved_inputs"))} className="max-h-72" />
          </TabsContent>
          <TabsContent value="output" className="space-y-2">
            {t.artifacts.length === 0 && <p className="text-xs text-muted-foreground">No artifacts published.</p>}
            {t.artifacts.map((a) => <ArtifactRow key={a.id} a={a} projectId={projectId} />)}
            <div className="pt-2 text-xs font-medium">Structured result</div>
            <JsonView data={Object.fromEntries(Object.entries(t.output ?? {}).filter(([k]) => !["resolved_inputs", "plan_tasks"].includes(k)))} className="max-h-96" />
          </TabsContent>
          <TabsContent value="tools" className="space-y-1.5">
            {t.tool_calls.map((c) => (
              <details key={c.id} className="group rounded-md border border-border/60">
                <summary className="flex cursor-pointer list-none items-center gap-2 px-2.5 py-1.5 text-xs">
                  <ChevronRight className="size-3 transition-transform group-open:rotate-90" />
                  <span className={cn("size-1.5 rounded-full", c.status === "ok" ? "bg-emerald-400" : c.status === "running" ? "animate-pulse bg-cyan-300" : "bg-rose-400")} />
                  <span className="font-mono">{c.tool}</span>
                  <span className="ml-auto text-muted-foreground">{fmtTime(c.started_at)} · {c.duration_ms}ms</span>
                </summary>
                <div className="grid gap-2 border-t border-border/60 p-2.5">
                  <div className="text-[10px] uppercase text-muted-foreground">arguments</div><JsonView data={c.args} className="max-h-60" />
                  <div className="text-[10px] uppercase text-muted-foreground">result</div><JsonView data={c.result} className="max-h-60" />
                </div>
              </details>
            ))}
          </TabsContent>
          <TabsContent value="logs">
            <div className="rounded-lg border border-border bg-black/40 p-3 font-mono text-[11px] leading-relaxed">
              {t.logs.map((l) => (
                <div key={l.id} className={cn("whitespace-pre-wrap", l.level === "error" ? "text-rose-300" : l.level === "warning" ? "text-amber-300" : "text-zinc-300")}>
                  <span className="text-zinc-600">{fmtTime(l.ts)} a{l.attempt} </span>{l.message}
                </div>
              ))}
              {t.logs.length === 0 && <span className="text-zinc-500">no logs</span>}
            </div>
          </TabsContent>
        </div>
      </Tabs>
    </div>
  );
}
