"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type GFEvent, type Graph, type Project } from "./api";
import { useEventStream } from "./sse";

export function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
}

/** Project + graph state, refreshed from the API whenever a persisted event for the project arrives. */
export function useProjectLive(id: string) {
  const [project, setProject] = useState<Project | null>(null);
  const [graph, setGraph] = useState<Graph | null>(null);
  const [events, setEvents] = useState<GFEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [liveLogs, setLiveLogs] = useState<Record<string, string>>({});
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const listeners = useRef(new Set<(e: GFEvent) => void>());

  const refresh = useCallback(() => {
    api<Project>(`/api/projects/${id}`).then(setProject).catch((e) => setError(String(e.message)));
    api<Graph>(`/api/projects/${id}/graph`).then(setGraph).catch(() => {});
  }, [id]);

  useEffect(() => {
    refresh();
    api<GFEvent[]>(`/api/projects/${id}/events?limit=2000`).then(setEvents).catch(() => {});
  }, [id, refresh]);

  const connected = useEventStream(id, (e) => {
    setEvents((prev) => (prev.length && prev[prev.length - 1].seq >= e.seq ? prev : [...prev, e]));
    if ((e.event_type === "agent.log" || e.event_type === "agent.progress") && e.task_id) {
      setLiveLogs((m) => ({ ...m, [e.task_id!]: e.payload.message }));
    }
    listeners.current.forEach((fn) => fn(e));
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(refresh, e.event_type === "agent.log" || e.event_type === "tool.called" ? 1200 : 250);
  });

  const subscribe = useCallback((fn: (e: GFEvent) => void) => {
    listeners.current.add(fn);
    return () => listeners.current.delete(fn);
  }, []);

  return { project, graph, events, error, connected, refresh, liveLogs, subscribe };
}
