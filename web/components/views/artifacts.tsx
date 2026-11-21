"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Download, File, FileArchive, FileCode2, FileImage, FileJson, FileText, Grid3x3, List, Search } from "lucide-react";
import { api, contentUrl, type Artifact } from "@/lib/api";
import { ago, fmtBytes } from "@/lib/format";
import { useProject } from "@/components/gf/project-context";
import { JsonView } from "@/components/gf/json-view";
import { AgentIcon, ProvenanceBadge } from "@/components/gf/status";
import { Input } from "@/components/ui/input";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type Row = Artifact & { versions: number };

function iconFor(a: Artifact) {
  if (a.content_type.startsWith("image/")) return FileImage;
  if (a.content_type.includes("json")) return FileJson;
  if (a.content_type.includes("zip")) return FileArchive;
  if (a.name.endsWith(".ts") || a.name.endsWith(".html") || a.name.endsWith(".mjs")) return FileCode2;
  if (a.content_type.startsWith("text/")) return FileText;
  return File;
}

function Preview({ a }: { a: Artifact }) {
  const [text, setText] = useState<string | null>(null);
  const isImg = a.content_type.startsWith("image/");
  const isText = a.content_type.includes("json") || a.content_type.startsWith("text/");
  useEffect(() => {
    if (isText && a.size < 3_000_000) fetch(contentUrl(a.id)).then((r) => r.text()).then(setText).catch(() => setText("(failed to load)"));
  }, [a.id, isText, a.size]);
  if (isImg) {
    return (
      <div className="grid place-items-center rounded-lg border border-border p-4"
        style={{ backgroundImage: "repeating-conic-gradient(#ffffff08 0% 25%, transparent 0% 50%)", backgroundSize: "20px 20px" }}>
        <img src={contentUrl(a.id)} alt={a.name} className="max-h-[60vh] max-w-full object-contain" />
      </div>
    );
  }
  if (isText) {
    if (text === null) return <div className="text-xs text-muted-foreground">Loading…</div>;
    let parsed: unknown = undefined;
    if (a.content_type.includes("json")) {
      try { parsed = JSON.parse(text); } catch { /* render as text */ }
    }
    if (parsed !== undefined) return <JsonView data={parsed} className="max-h-[65vh]" />;
    return <JsonView data={text} className="max-h-[65vh] whitespace-pre-wrap" />;
  }
  return (
    <div className="rounded-lg border border-border p-8 text-center text-sm text-muted-foreground">
      Binary artifact ({fmtBytes(a.size)}). <a className="text-violet-300 hover:underline" href={contentUrl(a.id, true)}>Download</a>
    </div>
  );
}

export function ArtifactExplorer() {
  const { id, events } = useProject();
  const router = useRouter();
  const params = useSearchParams();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [q, setQ] = useState("");
  const [gallery, setGallery] = useState(false);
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
  const filtered = useMemo(() => (rows ?? []).filter((r) => r.name.toLowerCase().includes(q.toLowerCase())), [rows, q]);
  const groups = useMemo(() => {
    const g: Record<string, Row[]> = {};
    filtered.forEach((r) => {
      const parts = r.name.split("/");
      const key = parts.length > 1 ? (parts[0] === "qa" ? `qa/${parts[1]}` : parts[0]) : "root";
      (g[key] ??= []).push(r);
    });
    return Object.entries(g).sort(([a], [b]) => (a === "root" ? -1 : b === "root" ? 1 : a.localeCompare(b)));
  }, [filtered]);
  const images = filtered.filter((r) => r.content_type.startsWith("image/"));

  return (
    <div className="grid h-[calc(100vh-9.5rem)] grid-cols-1 md:grid-cols-[340px_1fr]">
      <div className="flex min-h-0 flex-col border-r border-border">
        <div className="flex items-center gap-2 border-b border-border p-2">
          <div className="relative flex-1">
            <Search className="absolute left-2 top-2 size-4 text-muted-foreground" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter artifacts" className="h-8 pl-8 text-xs" />
          </div>
          <button title="Toggle gallery" onClick={() => setGallery((g) => !g)} className="rounded-md border border-border p-1.5 text-muted-foreground hover:text-foreground">
            {gallery ? <List className="size-4" /> : <Grid3x3 className="size-4" />}
          </button>
        </div>
        <div className="gf-scroll min-h-0 flex-1 overflow-y-auto">
          {rows === null && <div className="p-4 text-xs text-muted-foreground">Loading…</div>}
          {groups.map(([g, items]) => (
            <div key={g}>
              <div className="sticky top-0 z-10 bg-background/95 px-3 py-1.5 text-[10px] font-medium uppercase tracking-wider text-muted-foreground backdrop-blur">{g}/ <span className="opacity-60">{items.length}</span></div>
              {items.map((r) => {
                const I = iconFor(r);
                return (
                  <button key={r.id} onClick={() => select(r.id)} className={cn("flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-accent/40",
                    detail?.name === r.name && "bg-accent/60")}>
                    <I className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="min-w-0 flex-1 truncate">{g === "root" ? r.name : r.name.split("/").slice(g.split("/").length).join("/")}</span>
                    {r.versions > 1 && <span className="text-[10px] text-muted-foreground">v{r.version}</span>}
                    {r.validation_status === "invalid" && <span className="size-1.5 rounded-full bg-rose-400" />}
                    {r.validation_status === "warning" && <span className="size-1.5 rounded-full bg-amber-400" />}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <div className="gf-scroll min-h-0 overflow-y-auto p-5">
        {gallery ? (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
            {images.map((r) => (
              <button key={r.id} onClick={() => { setGallery(false); select(r.id); }} className="group overflow-hidden rounded-lg border border-border bg-card/40 text-left hover:border-violet-400/50">
                <div className="grid aspect-square place-items-center p-2" style={{ backgroundImage: "repeating-conic-gradient(#ffffff08 0% 25%, transparent 0% 50%)", backgroundSize: "16px 16px" }}>
                  <img src={contentUrl(r.id)} alt={r.name} loading="lazy" className="max-h-full max-w-full object-contain" />
                </div>
                <div className="flex items-center gap-1 border-t border-border px-2 py-1"><span className="min-w-0 flex-1 truncate text-[10px]">{r.name}</span><ProvenanceBadge provenance={r.provenance} /></div>
              </button>
            ))}
          </div>
        ) : detail && selectedId ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="font-mono text-sm">{detail.name}</h2>
                  <ProvenanceBadge provenance={detail.provenance} />
                  <span className={cn("text-[11px]", detail.validation_status === "valid" ? "text-emerald-300" : detail.validation_status === "invalid" ? "text-rose-300" : "text-amber-300")}>{detail.validation_status}</span>
                </div>
                <div className="mt-1 flex items-center gap-2 text-[11px] text-muted-foreground">
                  <AgentIcon agent={detail.agent} className="size-3" />{detail.agent} · {detail.type} · {fmtBytes(detail.size)} · {ago(detail.created_at)} · sha256 {detail.sha256.slice(0, 10)}
                </div>
                {detail.validation_notes?.length > 0 && <div className="mt-1 text-[11px] text-amber-300">{detail.validation_notes.join("; ")}</div>}
              </div>
              <div className="flex items-center gap-2">
                {Array.isArray(detail.versions) && detail.versions.length > 1 && (
                  <select value={detail.id} onChange={(e) => select(e.target.value)} className="h-8 rounded-md border border-input bg-transparent px-2 text-xs">
                    {detail.versions.map((v: Artifact) => <option key={v.id} value={v.id} className="bg-popover">v{v.version} · {ago(v.created_at)}</option>)}
                  </select>
                )}
                <a href={contentUrl(detail.id, true)} className={cn(buttonVariants({ size: "sm", variant: "outline" }), "gap-1")}><Download className="size-3.5" />Download</a>
              </div>
            </div>
            <Preview key={detail.id} a={detail} />
            {Object.keys(detail.metadata ?? {}).length > 0 && (
              <div><div className="mb-1 text-xs font-medium">Metadata</div><JsonView data={detail.metadata} className="max-h-72" /></div>
            )}
          </div>
        ) : (
          <div className="grid h-full place-items-center text-sm text-muted-foreground">Select an artifact to preview it. {rows && `${rows.length} artifacts in this project.`}</div>
        )}
      </div>
    </div>
  );
}
