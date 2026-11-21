"use client";
import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import { createContext, useContext, useState } from "react";
import { Ban, CheckCheck, Coins, ExternalLink, Gamepad2, Network, Package, Timer, Zap } from "lucide-react";
import { api, API_URL } from "@/lib/api";
import { fmtDuration, since } from "@/lib/format";
import { useNow, useProjectLive } from "@/lib/hooks";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { StatusPill } from "./status";

type Ctx = ReturnType<typeof useProjectLive> & { id: string };
const ProjectCtx = createContext<Ctx | null>(null);
export const useProject = () => {
  const c = useContext(ProjectCtx);
  if (!c) throw new Error("useProject outside ProjectFrame");
  return c;
};

export function ProjectFrame({ children }: { children: React.ReactNode }) {
  const { id } = useParams<{ id: string }>();
  const live = useProjectLive(id);
  const path = usePathname();
  const now = useNow(1000);
  const [acting, setActing] = useState(false);
  const p = live.project;
  const tabs = [
    { href: `/projects/${id}`, label: "Control room", icon: Network },
    { href: `/projects/${id}/artifacts`, label: "Artifacts", icon: Package },
    { href: `/projects/${id}/play`, label: "Play", icon: Gamepad2 },
  ];
  const act = async (what: "cancel" | "approve") => {
    setActing(true);
    try { await api(`/api/projects/${id}/${what}`, { method: "POST" }); live.refresh(); } finally { setActing(false); }
  };
  const elapsed = p?.started_at ? (p.completed_at ? p.duration_s : since(p.started_at, now)) : null;
  return (
    <ProjectCtx.Provider value={{ ...live, id }}>
      <div className="border-b border-border bg-card/30 px-6 pt-4">
        {live.error && !p && <div className="pb-4 text-sm text-rose-300">{live.error}</div>}
        {p && (
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex items-center gap-2.5">
                <h1 className="truncate text-lg font-semibold tracking-tight">{p.title}</h1>
                <StatusPill status={p.status} />
                <span className={cn("flex items-center gap-1 text-[11px]", live.connected ? "text-emerald-300/80" : "text-muted-foreground")}>
                  <Zap className="size-3" />{live.connected ? "live" : "reconnecting"}
                </span>
              </div>
              <p className="mt-1 line-clamp-2 max-w-3xl text-xs text-muted-foreground">{p.request}</p>
              {p.error && <p className="mt-1 max-w-3xl text-xs text-rose-300">{p.error}</p>}
            </div>
            <div className="flex items-center gap-4 text-[11px] text-muted-foreground">
              <span className="flex items-center gap-1"><Timer className="size-3.5" />{fmtDuration(elapsed)}</span>
              <span className="flex items-center gap-1"><Coins className="size-3.5" />${(p.cost_usd ?? 0).toFixed(3)} · {(p.tokens ?? 0).toLocaleString()} tok</span>
              {p.template && <span className="font-mono">{p.template}</span>}
              {p.summary?.play_url && (
                <a href={p.summary.play_url} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-violet-300 hover:underline">
                  preview <ExternalLink className="size-3" />
                </a>
              )}
              {p.status === "awaiting_approval" && (
                <Button size="sm" disabled={acting} onClick={() => act("approve")} className="gap-1"><CheckCheck className="size-3.5" />Approve release</Button>
              )}
              {["queued", "running", "awaiting_approval"].includes(p.status) && (
                <Button size="sm" variant="outline" disabled={acting} onClick={() => act("cancel")} className="gap-1"><Ban className="size-3.5" />Cancel</Button>
              )}
            </div>
          </div>
        )}
        <nav className="mt-3 flex gap-1">
          {tabs.map((t) => {
            const active = path === t.href || (t.href.endsWith(id) && path.includes("/tasks/"));
            return (
              <Link key={t.href} href={t.href} className={cn("flex items-center gap-1.5 border-b-2 px-3 pb-2 text-[13px] transition-colors",
                active ? "border-violet-400 text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
                <t.icon className="size-3.5" />{t.label}
              </Link>
            );
          })}
          <a href={`${API_URL}/docs`} target="_blank" rel="noreferrer" className="ml-auto pb-2 text-[11px] text-muted-foreground hover:text-foreground">API docs</a>
        </nav>
      </div>
      {children}
    </ProjectCtx.Provider>
  );
}
