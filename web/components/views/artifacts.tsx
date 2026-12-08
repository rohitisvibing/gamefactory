"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api, contentUrl, type Artifact } from "@/lib/api";
import { ago, fmtBytes } from "@/lib/format";
import { useProject } from "@/components/gf/project-context";
import { JsonView } from "@/components/gf/json-view";
import { agentName } from "@/components/gf/tiles";
import { buttonVariants } from "@/components/ui/button";

type Row = Artifact & { versions: number };

const MADE_BY: Record<string, string> = { ai: "Made by AI", procedural: "Drawn by code, not AI", deterministic: "Made by rules, not AI",
  computed: "Computed", build: "Build output", user: "Uploaded by you" };

const GROUPS: [string, (r: Row) => boolean][] = [
  ["Images", (r) => r.name.startsWith("assets/") && r.content_type.startsWith("image/")],
  ["Screenshots", (r) => r.content_type.startsWith("image/")],
  ["Builds", (r) => r.content_type.includes("zip") || r.type === "build"],
  ["Code", (r) => /\.(ts|mjs|js|html|css)$/.test(r.name) || r.type === "code"],
  ["Reports", (r) => r.type === "report"],
  ["Documents", () => true],
];

function Preview({ a }: { a: Artifact }) {
  const [text, setText] = useState<string | null>(null);
  const isImg = a.content_type.startsWith("image/");
  const isText = (a.content_type.includes("json") || a.content_type.startsWith("text/")) && a.size < 3_000_000;
  useEffect(() => {
    if (isText) fetch(contentUrl(a.id)).then((r) => r.text()).then(setText).catch(() => setText("This file couldn’t be loaded."));
  }, [a.id, isText]);
   
  if (isImg) return <img src={contentUrl(a.id)} alt={a.name} className="checker max-h-[70vh] max-w-full rounded object-contain" />;
  if (!isText || text === null) return null;
  let data: unknown = text;
  if (a.content_type.includes("json")) try { data = JSON.parse(text); } catch { /* show as text */ }
  return <JsonView data={data} className={typeof data === "string" ? "max-h-[70vh] whitespace-pre-wrap" : "max-h-[70vh]"} />;
}

export function ArtifactExplorer() {
  const { id, events } = useProject();
  const router = useRouter();
  const params = useSearchParams();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [q, setQ] = useState("");
  const [detail, setDetail] = useState<Artifact | null>(null);
  const selectedId = params.get("a");
  const artifactEvents = events.filter((e) => e.event_type === "artifact.created").length;

  useEffect(() => {
    api<Row[]>(`/api/projects/${id}/artifacts`).then(setRows).catch(() => setRows([]));
  }, [id, artifactEvents]);

  useEffect(() => {
    if (!selectedId) return;
    api<Artifact>(`/api/artifacts/${selectedId}`).then(setDetail).catch(() => setDetail(null));
  }, [selectedId]);

  const select = (aid: string) => router.replace(`/projects/${id}/artifacts?a=${aid}`, { scroll: false });
  const filtered = useMemo(() => (rows ?? []).filter((r) => !r.name.startsWith("game-draft/") && r.name.toLowerCase().includes(q.toLowerCase())), [rows, q]);
  const groups = useMemo(() => {
    const out: Record<string, Row[]> = {};
    filtered.forEach((r) => (out[GROUPS.find(([, is]) => is(r))![0]] ??= []).push(r));
    return GROUPS.map(([g]) => [g, out[g] ?? []] as const).filter(([, rows]) => rows.length);
  }, [filtered]);

  if (selectedId) {
    if (!detail || detail.id !== selectedId) return null;
    const versions: Artifact[] = Array.isArray(detail.versions) ? detail.versions : [];
    return (
      <div className="page pb-24">
        <button className="link" onClick={() => router.replace(`/projects/${id}/artifacts`, { scroll: false })}>All files</button>
        <div className="mt-8 flex flex-wrap items-center justify-between gap-6">
          <h2 className="min-w-0 text-xl font-semibold break-all">{detail.name}</h2>
          <div className="flex items-center gap-6">
            {versions.length > 1 && <select aria-label="Version" className="field w-auto!" value={detail.id} onChange={(e) => select(e.target.value)}>
              {versions.map((v) => <option key={v.id} value={v.id}>Version {v.version}, {ago(v.created_at)}</option>)}</select>}
            <a href={contentUrl(detail.id, true)} className={buttonVariants()}>Download</a>
          </div>
        </div>
        <p className="mt-2 text-muted-foreground">{MADE_BY[detail.provenance] ?? detail.provenance}. Saved by {agentName(detail.agent)} {ago(detail.created_at)}, {fmtBytes(detail.size)}.</p>
        {detail.validation_status !== "valid" && <p className="mt-2 text-destructive">{detail.validation_status === "unvalidated" ? "Not checked" : "Problems found"}{detail.validation_notes?.length ? `: ${detail.validation_notes.join("; ")}` : ""}</p>}
        <div className="mt-10"><Preview key={detail.id} a={detail} /></div>
        <details className="mt-10"><summary className="link w-fit">Details</summary><JsonView data={{ sha256: detail.sha256, type: detail.type, ...detail.metadata }} className="mt-4 max-h-96" /></details>
      </div>
    );
  }
  return (
    <div className="page pb-24">
      <input type="search" aria-label="Find a file" placeholder="Find a file" className="field max-w-md" value={q} onChange={(e) => setQ(e.target.value)} />
      {rows && !filtered.length && <p className="mt-10 text-muted-foreground">{q ? `No file matches “${q}”.` : "Files appear here as the agents make them."}</p>}
      {groups.map(([g, items]) => {
        const pictures = g === "Images" || g === "Screenshots";
        const list = pictures ? (
          <ul className="grid grid-cols-3 gap-6 sm:grid-cols-4 lg:grid-cols-6">{items.map((r) => (
            <li key={r.id}><button className="block w-full text-left" onClick={() => select(r.id)}>
              { }
              <img src={contentUrl(r.id)} alt="" loading="lazy" className={`aspect-square w-full rounded ${g === "Images" ? "checker object-contain" : "object-cover object-top"}`} />
              <span className="mt-2 block truncate text-sm">{r.name.split("/").pop()!.replace(/\.\w+$/, "")}</span></button></li>))}</ul>
        ) : (
          <ul className="columns-1 gap-10 sm:columns-2 lg:columns-3">{items.map((r) => (
            <li key={r.id} className="break-inside-avoid py-1"><button className="link max-w-full truncate" title={r.name} onClick={() => select(r.id)}>{r.name}</button></li>))}</ul>
        );
        return <details key={g} open={pictures || g === "Documents" || !!q} className="mt-16"><summary className="mb-6 w-fit text-xl font-semibold">{g}</summary>{list}</details>;
      })}
    </div>
  );
}
