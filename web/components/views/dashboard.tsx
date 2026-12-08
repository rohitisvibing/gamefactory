"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Radio } from "lucide-react";
import { api, type Project } from "@/lib/api";
import { useEventStream } from "@/lib/sse";
import { Bot } from "@/components/gf/bot";
import { AGENTS, stateWord, Tiles, tileStates } from "@/components/gf/tiles";
import { MakeForm } from "./make-form";

function Cover({ p }: { p: Project }) {
  const word = stateWord(p);
  return (
    <Link href={`/projects/${p.id}${p.summary?.play_url ? "/play" : ""}`} className="block">
      <Tiles project={p} />
      <span className="mt-4 block font-semibold">{p.title}</span>
      {word && <span className={p.status === "failed" ? "text-destructive" : "text-muted-foreground"}>{word}</span>}
    </Link>
  );
}

/** A game being made right now: the whole crew, with whoever is working awake. */
function LiveRun({ p }: { p: Project }) {
  const states = tileStates(p.agents);
  return (
    <Link href={`/projects/${p.id}`} className="block bg-card px-6 py-8 md:px-10">
      <span className="flex flex-wrap items-baseline justify-between gap-x-6"><span className="text-xl font-semibold">{p.title}</span><span className="flex items-center gap-2"><Radio className="size-4 self-center" />{stateWord(p)}</span></span>
      <span className="mt-8 grid grid-cols-3 justify-items-center gap-y-6 sm:grid-cols-5 lg:grid-cols-9">
        {AGENTS.map((a, i) => <span key={a.id} className="flex flex-col items-center gap-2"><Bot agent={a.id} state={states[i]} size={64} /><span className={states[i] === "working" ? "font-semibold" : "text-muted-foreground"}>{a.name}</span><span className="sr-only">{states[i]}</span></span>)}
      </span>
    </Link>
  );
}

export function DashboardView() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const router = useRouter();
  const [all, setAll] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(() => { api<Project[]>("/api/projects?limit=60").then(setProjects).catch(() => {}); }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);
  useEventStream(null, () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(load, 400);
  });

  const stopped = projects?.filter((p) => p.status === "cancelled").length ?? 0;
  const isLive = (p: Project) => ["queued", "running", "awaiting_approval"].includes(p.status);
  const live = projects?.filter(isLive) ?? [];
  const shown = projects?.filter((p) => !isLive(p) && (all || p.status !== "cancelled")) ?? [];
  return (
    <div className="page pb-24">
      <h1 className="sr-only">GameForge</h1>
      <section className="pt-4 pb-16 md:pt-10 md:pb-24"><MakeForm onMade={(id) => router.push(`/projects/${id}`)} /></section>
      {live.length > 0 && <section aria-label="Being made" className="mb-16 space-y-6 md:mb-24">{live.map((p) => <LiveRun key={p.id} p={p} />)}</section>}
      {shown.length > 0 && (
        <ul aria-label="Your games" className="grid grid-cols-2 gap-x-6 gap-y-10 md:grid-cols-3 md:gap-x-10 md:gap-y-16">
          {shown.map((p) => <li key={p.id}><Cover p={p} /></li>)}
        </ul>
      )}
      {stopped > 0 && <button className="link mt-16" onClick={() => setAll((v) => !v)}>{all ? "Hide stopped games" : "Show stopped games"}</button>}
    </div>
  );
}
