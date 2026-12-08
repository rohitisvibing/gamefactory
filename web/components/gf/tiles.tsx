import { contentUrl, type Project } from "@/lib/api";
import { cn } from "@/lib/utils";

export type TileState = "waiting" | "working" | "done" | "failed";

/** The nine agents in pipeline order, one per tile. `also` maps agents from the older eleven-agent system. */
export const AGENTS: { id: string; name: string; also?: string[] }[] = [
  { id: "spec", name: "Spec" }, { id: "architect", name: "Architect" }, { id: "designer", name: "Designer", also: ["level_designer"] },
  { id: "art_director", name: "Art director" }, { id: "asset_gen", name: "Artist" },
  { id: "gameplay", name: "Engineer", also: ["mechanics", "levels"] },
  { id: "assembly", name: "Assembly" }, { id: "qa", name: "Tester" }, { id: "release", name: "Release" },
];

export const agentName = (id: string, fallback = id) => AGENTS.find((a) => a.id === id || a.also?.includes(id))?.name ?? fallback;

export function toState(status: string | undefined): TileState {
  if (status === "succeeded") return "done";
  if (status === "running" || status === "awaiting_approval") return "working";
  if (status === "failed") return "failed";
  return "waiting";
}

/** Current state of each tile, from each agent's latest stored task status. */
export function tileStates(agents: Record<string, string> = {}): TileState[] {
  return AGENTS.map((a) => {
    const s = [a.id, ...(a.also ?? [])].filter((id) => id in agents).map((id) => toState(agents[id]));
    if (!s.length) return "waiting";
    return (["failed", "working", "waiting", "done"] as const).find((x) => s.includes(x))!;
  });
}

const WORKING: Record<string, string> = {
  spec: "Writing the spec", architect: "Planning", designer: "Designing", art_director: "Choosing a look", asset_gen: "Drawing",
  gameplay: "Coding", assembly: "Building", qa: "Testing", release: "Releasing",
};

/** One short phrase for a game's state; empty when it is ready to play, because the picture says so. */
export function stateWord(p: Pick<Project, "status" | "agents">): string {
  if (p.status === "completed") return "";
  if (p.status === "failed") return "Failed";
  if (p.status === "cancelled") return "Stopped";
  if (p.status === "awaiting_approval") return "Needs your approval";
  const busy = AGENTS.filter((_, i) => tileStates(p.agents)[i] === "working").map((a) => WORKING[a.id]);
  return busy.at(-1) ?? "Waiting to start";
}

export function Tiles({ project, seam = 4, className }: { project: Pick<Project, "status" | "agents" | "cover">; seam?: number; className?: string }) {
  const states = tileStates(project.agents);
  const whole = project.status === "completed" && !!project.cover;
  return (
    <span className={cn("tiles", className)} style={{ "--seam": `${seam}px` } as React.CSSProperties}
      data-picture={project.cover ? "" : undefined} data-whole={whole ? "" : undefined} aria-hidden>
      { }
      {project.cover && <img src={contentUrl(project.cover)} alt="" loading="lazy" />}
      <span className="tiles-grid">{states.map((s, i) => <span key={AGENTS[i].id} className="tile" data-state={s} />)}</span>
    </span>
  );
}
