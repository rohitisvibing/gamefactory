"use client";
import { useEffect, useRef, useState } from "react";
import { API_URL, type GFEvent } from "./api";

/**
 * Subscribe to the persisted GameForge event stream (SSE backed by Postgres LISTEN/NOTIFY).
 * Reconnects automatically and resumes from the last seen sequence number, so no events are lost.
 */
export function useEventStream(projectId: string | null | undefined, onEvent: (e: GFEvent) => void, after?: number) {
  const handler = useRef(onEvent);
  useEffect(() => {
    handler.current = onEvent;
  });
  const [connected, setConnected] = useState(false);
  const lastSeq = useRef<number | undefined>(after);

  useEffect(() => {
    if (after !== undefined && lastSeq.current === undefined) lastSeq.current = after;
  }, [after]);

  useEffect(() => {
    if (projectId === undefined) return;
    let es: EventSource | null = null;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | null = null;
    const connect = () => {
      const params = new URLSearchParams();
      if (projectId) params.set("project_id", projectId);
      if (lastSeq.current !== undefined) params.set("after", String(lastSeq.current));
      es = new EventSource(`${API_URL}/api/events/stream?${params}`);
      es.onopen = () => setConnected(true);
      es.addEventListener("gameforge", (msg) => {
        const ev = JSON.parse((msg as MessageEvent).data) as GFEvent;
        lastSeq.current = ev.seq;
        handler.current(ev);
      });
      es.onerror = () => {
        setConnected(false);
        es?.close();
        if (!closed) retry = setTimeout(connect, 2000);
      };
    };
    connect();
    return () => {
      closed = true;
      if (retry) clearTimeout(retry);
      es?.close();
    };
  }, [projectId]);

  return connected;
}
