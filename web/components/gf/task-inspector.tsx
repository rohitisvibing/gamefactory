"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, contentUrl, type Artifact, type GFEvent, type TaskDetail } from "@/lib/api";
import { fmtBytes, fmtDuration, fmtTime, since } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Bot } from "./bot";
import { JsonView } from "./json-view";
import { agentName, toState } from "./tiles";

function FileRow({ a, projectId }: { a: Artifact; projectId: string }) {
  return (
    <li className="flex items-center gap-4">
      { }
      {a.content_type.startsWith("image/") && <img src={contentUrl(a.id)} alt="" className="checker size-10 rounded object-contain" />}
      <Link href={`/projects/${projectId}/artifacts?a=${a.id}`} className="link min-w-0 flex-1 truncate">{a.name}</Link>
      <span className="shrink-0 text-muted-foreground">{a.validation_status === "valid" ? fmtBytes(a.size) : a.validation_status}</span>
      <a href={contentUrl(a.id, true)} className="link shrink-0" aria-label={`Download ${a.name}`}>Download</a>
    </li>
  );
}

function Raw({ title, data }: { title: string; data: unknown }) {
  return <details className="mt-6"><summary className="link w-fit">{title}</summary><JsonView data={data} className="mt-4 max-h-96" /></details>;
}

const without = (o: Record<string, unknown> | null | undefined, ...keys: string[]) => Object.fromEntries(Object.entries(o ?? {}).filter(([k]) => !keys.includes(k)));
type Bug = { id?: string; title: string; details: string; severity: string; owner_agent: string };

export function TaskInspector({ projectId, taskId, subscribe, full = false }: {
  projectId: string; taskId: string; subscribe?: (fn: (e: GFEvent) => void) => () => void; full?: boolean;
}) {
  const [tab, setTab] = useState("Result");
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

  if (err) return <p className="p-6 text-destructive">This work couldn’t be opened. {err}</p>;
  if (!t) return null;
  const dur = t.status === "running" ? since(t.started_at, now) : t.duration_s;
  const retry = async () => {
    try { await api(`/api/projects/${projectId}/tasks/${taskId}/retry`, { method: "POST" }); load(); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };
  const tabs = ["Result", "Files in", "Files out", "Tool calls", "Log"];
  const bugs: Bug[] = t.output?.bugs?.length ? t.output.bugs : t.input?.bugs ?? [];
  const details: [string, string][] = [
    ["Time", fmtDuration(dur)], ["Estimated cost", `$${t.cost_usd.toFixed(3)}`], ["Tokens in", t.tokens_in.toLocaleString()],
    ["Tokens out", t.tokens_out.toLocaleString()], ["Attempt", `${t.attempt} of ${t.max_attempts}`], ["Started", fmtTime(t.started_at)],
    ["Finished", fmtTime(t.finished_at)], ["Worker", t.worker_id ?? "None"], ["Stage", t.stage], ["Time limit", fmtDuration(t.timeout_seconds)],
    ...(t.output?.strategy ? [["Method", t.output.strategy] as [string, string]] : []), ...(t.output?.verdict ? [["Verdict", t.output.verdict] as [string, string]] : []),
  ];

  return (
    <div className={cn("flex min-h-0 flex-col text-base", full ? "max-w-3xl" : "h-full p-6 sm:p-10")}>
      <div className="flex items-center gap-4 pr-10">
        <Bot agent={t.agent} state={toState(t.status)} size={72} />
        <div className="min-w-0">
          <h2 className="text-xl leading-tight font-semibold">{agentName(t.agent, t.agent_name)}{t.kind === "fix" ? `, repair ${t.iteration}` : ""}</h2>
          <p className="text-muted-foreground">{t.name}</p>
        </div>
      </div>
      <div role="group" aria-label="Show" className="mt-8 flex flex-wrap gap-x-6 gap-y-2">
        {tabs.map((x) => <button key={x} aria-pressed={tab === x} className={tab === x ? "font-semibold" : "link"} onClick={() => setTab(x)}>{x}</button>)}
      </div>
      <div className={cn("mt-8 min-h-0 flex-1", !full && "overflow-y-auto")} tabIndex={full ? undefined : 0} role="region" aria-label={tab}>
        {tab === "Result" && (
          <>
            {t.error && <div className="mb-6 text-destructive"><p className="break-words">{t.error}</p>{t.status === "failed" && <Button className="mt-4" onClick={retry}>Try again</Button>}</div>}
            {t.output?.summary && <p>{t.output.summary}</p>}
            {bugs.length > 0 && <ul className="mt-6 space-y-6">{bugs.map((b, i) => (
              <li key={b.id ?? i}><p className="font-semibold">{b.title}</p><p className="break-words">{b.details}</p>
                <p className="text-sm text-muted-foreground">{b.severity}, for {agentName(b.owner_agent)}</p></li>))}</ul>}
            {t.error_history.length > 0 && <details className="mt-6"><summary className="link w-fit">Earlier attempts</summary>
              <ul className="mt-4 space-y-4">{t.error_history.map((h, i) => <li key={i}><p className="text-sm text-muted-foreground">Attempt {h.attempt}, {fmtTime(h.at)}</p><p className="break-words">{h.error}</p></li>)}</ul></details>}
            <details className="mt-6"><summary className="link w-fit">Details</summary>
              <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-10 gap-y-2">{details.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted-foreground">{k}</dt><dd className="break-all">{v}</dd></div>)}</dl></details>
            {!full && <Link href={`/projects/${projectId}/tasks/${taskId}`} className="link mt-6 inline-block">Open as a page</Link>}
          </>
        )}
        {tab === "Files in" && <>
          {t.input_artifacts.length ? <ul className="space-y-4">{t.input_artifacts.map((a) => <FileRow key={a.id} a={a} projectId={projectId} />)}</ul> : <p className="text-muted-foreground">No files read yet.</p>}
          <Raw title="Instructions" data={without(t.input, "resolved_inputs")} /></>}
        {tab === "Files out" && <>
          {t.artifacts.length ? <ul className="space-y-4">{t.artifacts.map((a) => <FileRow key={a.id} a={a} projectId={projectId} />)}</ul> : <p className="text-muted-foreground">No files saved yet.</p>}
          <Raw title="Full result" data={without(t.output, "resolved_inputs", "plan_tasks")} /></>}
        {tab === "Tool calls" && (t.tool_calls.length ? <ul className="space-y-4">{t.tool_calls.map((c) => (
          <li key={c.id}><details><summary className="flex list-none items-baseline justify-between gap-4">
            <span className={cn("link", c.status === "error" && "text-destructive")}>{c.tool}{c.status === "ok" ? "" : `, ${c.status}`}</span>
            <span className="shrink-0 text-sm text-muted-foreground tabular-nums">{fmtDuration(c.duration_ms / 1000)}</span></summary>
            <JsonView data={{ arguments: c.args, result: c.result }} className="mt-4 max-h-96" /></details></li>))}</ul> : <p className="text-muted-foreground">No tools used yet.</p>)}
        {tab === "Log" && (t.logs.length ? <ol className="space-y-3 font-mono text-sm">{t.logs.map((l) => (
          <li key={l.id} className={cn("break-words whitespace-pre-wrap", l.level === "error" && "text-destructive")}><span className="text-muted-foreground">{fmtTime(l.ts)} </span>{l.message}</li>))}</ol> : <p className="text-muted-foreground">Nothing logged yet.</p>)}
      </div>
    </div>
  );
}
