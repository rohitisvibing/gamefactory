"use client";
import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import { createContext, useContext, useState } from "react";
import { Check, FolderOpen, Gamepad2, Square, Workflow } from "lucide-react";
import { api } from "@/lib/api";
import { useProjectLive } from "@/lib/hooks";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { stateWord, Tiles } from "./tiles";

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
  const [acting, setActing] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const p = live.project;
  const act = async (what: "cancel" | "approve") => {
    setActing(true);
    setProblem(null);
    try { await api(`/api/projects/${id}/${what}`, { method: "POST" }); live.refresh(); }
    catch (e) { setProblem(e instanceof Error ? e.message : String(e)); } finally { setActing(false); }
  };
  const tabs = [
    { href: `/projects/${id}/play`, label: "Play", icon: Gamepad2 }, { href: `/projects/${id}`, label: "Workflow", icon: Workflow }, { href: `/projects/${id}/artifacts`, label: "Files", icon: FolderOpen },
  ];
  if (live.error && !p) return <p className="page text-destructive">This game couldn’t be opened. {live.error}</p>;
  return (
    <ProjectCtx.Provider value={{ ...live, id }}>
      {p && (
        <div className="page pt-2 pb-8">
          <div className="flex flex-wrap items-center gap-x-10 gap-y-6">
            <div className="flex min-w-0 items-center gap-6">
              <Tiles project={p} seam={2} className="w-14! shrink-0" />
              <div className="min-w-0">
                <h1 className="text-[2rem] leading-tight font-semibold">{p.title}</h1>
                {stateWord(p) && <p className={p.status === "failed" ? "text-destructive" : "text-muted-foreground"}>{stateWord(p)}</p>}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-x-8 gap-y-4 md:ml-auto">
              <nav aria-label="Game" className="flex gap-8">
                {tabs.map((t) => {
                  const on = path === t.href || (t.label === "Workflow" && path.includes("/tasks/"));
                  return <Link key={t.href} href={t.href} aria-current={on ? "page" : undefined} className={cn("flex items-center gap-2", on ? "font-semibold" : "text-muted-foreground hover:text-foreground")}><t.icon className="size-5" />{t.label}</Link>;
                })}
              </nav>
              {p.status === "awaiting_approval" && <Button disabled={acting} onClick={() => act("approve")}><Check />Approve release</Button>}
              {["queued", "running", "awaiting_approval"].includes(p.status) && <Button variant="outline" disabled={acting} onClick={() => act("cancel")}><Square />Stop</Button>}
            </div>
          </div>
          {p.error && <p className="mt-6 max-w-[72ch] text-destructive">{p.error}</p>}
          {problem && <p role="alert" className="mt-6 text-destructive">{problem}</p>}
        </div>
      )}
      {children}
    </ProjectCtx.Provider>
  );
}
