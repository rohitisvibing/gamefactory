"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Settings } from "lucide-react";
import { api, type SystemStatus } from "@/lib/api";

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

/** Only what stops games being made. Everything else belongs in Settings. */
function blocker(status: SystemStatus | null, error: string | null): string | null {
  if (error) return "The factory can’t be reached. Start it with “docker compose up -d”.";
  if (!status) return null;
  if (!status.workers.length) return "No workers are running, so games won’t start. Run “docker compose up -d worker”.";
  if (!status.llm.configured) return "Games need an AI model. Add ANTHROPIC_API_KEY to .env, then restart the workers.";
  if (!status.sandbox.available) return `Games can’t be built: ${status.sandbox.message}`;
  if (!status.storage.ok) return "File storage isn’t responding. Run “docker compose up -d s3”.";
  return null;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { status, error } = useSystemStatus();
  const problem = blocker(status, error);
  return (
    <>
      <header className="page flex items-baseline justify-between py-6 md:py-8">
        <Link href="/" className="text-xl font-semibold">GameForge</Link>
        <Link href="/settings" className="flex items-center gap-2 text-muted-foreground hover:text-foreground" aria-current={path === "/settings" ? "page" : undefined}><Settings className="size-5" />Settings</Link>
      </header>
      {problem && <p role="alert" className="page pb-6 text-destructive">{problem}</p>}
      <main>{children}</main>
    </>
  );
}
