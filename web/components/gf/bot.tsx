import { Blocks, Bug, ClipboardList, Code2, Compass, Hammer, type LucideIcon, Paintbrush, Palette, Rocket, Sparkles } from "lucide-react";
import { AGENTS, type TileState } from "./tiles";

type Look = { color: string; icon: LucideIcon; gear: React.ReactNode };

const BALL = <><path d="M32 14V7" /><circle cx="32" cy="5" r="3" fill="currentColor" /></>;
/** Nine characters. Colour and headgear belong to the role; the face belongs to the state. */
const LOOKS: Record<string, Look> = {
  spec: { color: "#5f8fb5", icon: ClipboardList, gear: BALL },
  architect: { color: "#8a7cb8", icon: Compass, gear: <path d="M14 14 32 3l18 11z" fill="currentColor" /> },
  designer: { color: "#d0885f", icon: Sparkles, gear: <path d="M32 2l2.6 5.2 5.8.8-4.2 4 1 5.6-5.2-2.6-5.2 2.6 1-5.6-4.2-4 5.8-.8z" fill="currentColor" /> },
  art_director: { color: "#c76f86", icon: Palette, gear: <><path d="M12 14c0-8 10-11 22-10 12 0 18 5 18 10z" fill="currentColor" /><path d="M34 4V1" /></> },
  asset_gen: { color: "#d9a441", icon: Paintbrush, gear: <><path d="M44 14 50 3" /><path d="M48 5l4-5 1 6z" fill="currentColor" /></> },
  gameplay: { color: "#4d9a86", icon: Code2, gear: <><path d="M9 32V24a23 19 0 0 1 46 0v8" /><path d="M6 27h6v12H6zM52 27h6v12h-6z" fill="currentColor" /></> },
  assembly: { color: "#a58a5c", icon: Hammer, gear: <><path d="M14 14a18 12 0 0 1 36 0z" fill="currentColor" /><path d="M9 14h46" /></> },
  qa: { color: "#7fa050", icon: Bug, gear: <><path d="M22 14 18 5M42 14l4-9" /><circle cx="18" cy="4" r="2.5" fill="currentColor" /><circle cx="46" cy="4" r="2.5" fill="currentColor" /></> },
  release: { color: "#b5654f", icon: Rocket, gear: <path d="M26 14c0-7 3-11 6-13 3 2 6 6 6 13z" fill="currentColor" /> },
};

export const slotOf = (agent: string) => AGENTS.findIndex((a) => a.id === agent || a.also?.includes(agent));
const lookOf = (agent: string): Look => LOOKS[AGENTS[slotOf(agent)]?.id] ?? { color: "#7d9085", icon: Blocks, gear: BALL };

function Face({ state }: { state: TileState }) {
  if (state === "working") return <g className="bot-eyes"><circle cx="25" cy="30" r="3.2" fill="#fff" /><circle cx="39" cy="30" r="3.2" fill="#fff" /></g>;
  if (state === "failed") return <path d="m22 27 6 6m0-6-6 6m14-6 6 6m0-6-6 6" stroke="#ffb4a6" strokeWidth="2.5" />;
  if (state === "done") return <path d="M21 31q4-5 8 0m6 0q4-5 8 0" stroke="#fff" strokeWidth="2.5" />;
  return <path d="M21 31h8m6 0h8" stroke="#9fb0a6" strokeWidth="2.5" />;
}

export function Bot({ agent, state, size = 72 }: { agent: string; state: TileState; size?: number }) {
  const { color, icon: Icon, gear } = lookOf(agent);
  const c = state === "waiting" ? "#b4c1b7" : color;
  return (
    <svg viewBox="0 0 64 72" width={size * 0.89} height={size} className="bot block overflow-visible" data-state={state} aria-hidden fill="none" strokeLinecap="round" strokeLinejoin="round">
      <g className="bot-body">
        <g color={state === "waiting" ? "#9aaa9f" : "#17332b"} stroke="currentColor" strokeWidth="2.5">{gear}</g>
        <path d="M15 56v7M49 56v7" stroke={c} strokeWidth="5" />
        <rect x="20" y="48" width="24" height="23" rx="5" fill={c} />
        <rect x="10" y="14" width="44" height="33" rx="9" fill={c} />
        <rect x="16" y="21" width="32" height="18" rx="6" fill={state === "failed" ? "#7c2218" : "#17332b"} />
        <Face state={state} />
        <Icon x={24.5} y={52} width={15} height={15} color={state === "waiting" ? "#f5f8f4" : "#fff"} strokeWidth={2.4} />
      </g>
    </svg>
  );
}
