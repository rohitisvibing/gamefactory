"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { AlertTriangle, Cpu, Factory, Image as ImageIcon, LayoutDashboard, Plus, Settings, Shield, Users } from "lucide-react";
import { api, type SystemStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Factory", icon: LayoutDashboard },
  { href: "/new", label: "New game", icon: Plus },
  { href: "/settings", label: "Agents & harness", icon: Settings },
];

function Pill({ ok, warn, icon: Icon, label, title }: { ok: boolean; warn?: boolean; icon: any; label: string; title: string }) {
  return (
    <span title={title} className={cn("inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px]",
      ok ? "border-emerald-500/20 text-emerald-300/90" : warn ? "border-amber-500/25 text-amber-300/90" : "border-rose-500/30 text-rose-300")}>
      <Icon className="size-3.5" />
      {label}
    </span>
  );
}

export function useSystemStatus(intervalMs = 10000) {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () => api<SystemStatus>("/api/system/status").then((s) => { if (alive) { setStatus(s); setError(null); } })
      .catch((e) => alive && setError(String(e.message || e)));
    load();
    const t = setInterval(load, intervalMs);
    return () => { alive = false; clearInterval(t); };
  }, [intervalMs]);
  return { status, error };
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { status, error } = useSystemStatus();
  const [showIssues, setShowIssues] = useState(false);
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-sidebar-border bg-sidebar px-3 py-4 md:flex">
        <Link href="/" className="mb-6 flex items-center gap-2 px-2">
          <div className="grid size-8 place-items-center rounded-lg bg-gradient-to-br from-violet-500 to-cyan-400 shadow-lg shadow-violet-500/20">
            <Factory className="size-4.5 text-white" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight">GameForge</div>
            <div className="text-[10px] text-muted-foreground">autonomous game studio</div>
          </div>
        </Link>
        <nav className="flex flex-col gap-0.5">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" || path.startsWith("/projects") : path.startsWith(n.href);
            return (
              <Link key={n.href} href={n.href} className={cn("flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] transition-colors",
                active ? "bg-sidebar-accent text-foreground" : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground")}>
                <n.icon className="size-4" />
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="mt-auto space-y-2 px-1 text-[11px] text-muted-foreground">
          <div className="flex items-center justify-between"><span>Workers</span><span className="font-mono text-foreground">{status?.workers.length ?? "—"}</span></div>
          <div className="flex items-center justify-between"><span>Capacity</span><span className="font-mono text-foreground">{status ? status.workers.reduce((a, w) => a + w.concurrency, 0) : "—"}</span></div>
          <div className="flex items-center justify-between"><span>Queue</span><span className="font-mono text-foreground">{status ? `${status.queue.running} run · ${status.queue.ready} ready` : "—"}</span></div>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-12 items-center gap-2 border-b border-border bg-background/80 px-4 backdrop-blur">
          <Link href="/" className="mr-2 flex items-center gap-2 md:hidden"><Factory className="size-4" /><span className="text-sm font-semibold">GameForge</span></Link>
          <div className="ml-auto flex flex-wrap items-center gap-1.5">
            {error && <Pill ok={false} icon={AlertTriangle} label="API unreachable" title={error} />}
            {status && (
              <>
                <Pill ok={status.llm.configured} warn icon={Cpu} label={status.llm.configured ? `${status.llm.provider} · ${status.llm.model}` : "LLM: rule-based"}
                  title={status.llm.configured ? "LLM provider configured" : "No LLM credentials: agents use deterministic strategies"} />
                <Pill ok={status.images.configured} warn icon={ImageIcon} label={status.images.configured ? `images · ${status.images.model}` : "images: procedural"}
                  title={status.images.configured ? "Image generation provider configured" : "No image credentials: sprites are rendered procedurally"} />
                <Pill ok={status.sandbox.available && status.sandbox.isolated} warn={status.sandbox.available} icon={Shield}
                  label={`sandbox · ${status.sandbox.mode}`} title={status.sandbox.message} />
                <Pill ok={status.workers.length > 0} icon={Users} label={`${status.workers.length} worker${status.workers.length === 1 ? "" : "s"}`}
                  title="Active background workers" />
                {status.issues.length > 0 && (
                  <button onClick={() => setShowIssues((v) => !v)} className="inline-flex items-center gap-1 rounded-md border border-amber-500/25 px-2 py-1 text-[11px] text-amber-300 hover:bg-amber-500/10">
                    <AlertTriangle className="size-3.5" />{status.issues.length} config notice{status.issues.length > 1 ? "s" : ""}
                  </button>
                )}
              </>
            )}
          </div>
        </header>
        {showIssues && status && status.issues.length > 0 && (
          <div className="border-b border-amber-500/20 bg-amber-500/5 px-4 py-2 text-xs">
            {status.issues.map((i, k) => (
              <div key={k} className={cn("py-0.5", i.severity === "error" ? "text-rose-300" : "text-amber-200/90")}>
                <span className="mr-2 font-mono uppercase opacity-70">{i.component}</span>{i.message}
              </div>
            ))}
          </div>
        )}
        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
