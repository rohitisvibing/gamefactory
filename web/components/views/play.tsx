"use client";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, Copy, Download, ExternalLink, Globe, Maximize2, RotateCcw, ShieldAlert, XCircle } from "lucide-react";
import { api, API_URL, contentUrl, type Artifact } from "@/lib/api";
import { useProject } from "@/components/gf/project-context";
import { Button, buttonVariants } from "@/components/ui/button";
import { ProvenanceBadge, StatusPill } from "@/components/gf/status";
import { cn } from "@/lib/utils";

type Report = { verdict: string; build_version: number; summary: Record<string, number>; unit_tests: { passed: number; total: number };
  checks: { id: string; status: string; details: string }[]; metrics: Record<string, number>;
  visual_review?: { matches_request: boolean; observed_genre: string; summary: string; quality_score: number;
    requirement_checks: string[] } | null };

export function PlayView() {
  const { id, project, graph, events } = useProject();
  const [nonce, setNonce] = useState(0);
  const [report, setReport] = useState<Report | null>(null);
  const [artifacts, setArtifacts] = useState<(Artifact & { versions: number })[]>([]);
  const frameBox = useRef<HTMLDivElement>(null);
  const artifactCount = events.filter((e) => e.event_type === "artifact.created").length;

  useEffect(() => {
    api<(Artifact & { versions: number })[]>(`/api/projects/${id}/artifacts`).then(async (rows) => {
      setArtifacts(rows);
      const tr = rows.find((r) => r.name === "test-report.json");
      if (tr) setReport(await fetch(contentUrl(tr.id)).then((r) => r.json()));
    }).catch(() => {});
  }, [id, artifactCount]);

  const latestBuild = useMemo(() => {
    const asm = (graph?.nodes ?? []).filter((n) => n.agent === "assembly" && n.verdict === "built");
    return asm.length ? asm[asm.length - 1].output?.build_version as number : null;
  }, [graph]);
  const released = project?.summary?.build_version ?? null;
  const version = released ?? latestBuild;
  const url = version ? `${API_URL}/play/${id}/${version}/index.html` : null;
  const shots = artifacts.filter((a) => a.name.startsWith(`qa/v${report?.build_version}/screenshots/`) && !a.name.includes("/levels/"));
  const manifest = artifacts.find((a) => a.name === "asset-manifest.json");
  const source = artifacts.find((a) => a.name === "source.zip");
  const bundle = artifacts.find((a) => a.name === "release-bundle.zip");

  if (!project) return null;
  return (
    <div className="grid gap-6 p-6 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          {url ? (
            <>
              <Button size="sm" variant="outline" className="gap-1" onClick={() => setNonce((n) => n + 1)}><RotateCcw className="size-3.5" />Restart</Button>
              <Button size="sm" variant="outline" className="gap-1" onClick={() => frameBox.current?.requestFullscreen?.()}><Maximize2 className="size-3.5" />Fullscreen</Button>
              <a href={url} target="_blank" rel="noreferrer" className={cn(buttonVariants({ size: "sm", variant: "outline" }), "gap-1")}><ExternalLink className="size-3.5" />Open</a>
              <button onClick={() => navigator.clipboard?.writeText(url)} className="flex items-center gap-1 truncate rounded-md border border-border px-2 py-1 font-mono text-[11px] text-muted-foreground hover:text-foreground">
                <Copy className="size-3" />{url}
              </button>
            </>
          ) : (
            <span className="text-sm text-muted-foreground">No playable build yet. It appears here as soon as the Assembly agent produces one.</span>
          )}
        </div>
        <div ref={frameBox} className="grid place-items-center overflow-hidden rounded-xl border border-border bg-black/60" style={{ height: "min(78vh, 900px)" }}>
          {url ? <iframe key={nonce} src={url} title={project.title} className="h-full w-full" allow="fullscreen; autoplay" />
            : <div className="text-sm text-muted-foreground"><StatusPill status={project.status} /></div>}
        </div>
        {version && !released && <p className="text-xs text-amber-300/90">Showing pre-release build v{version}; it has not passed release yet.</p>}
      </div>

      <aside className="space-y-4">
        <section className="rounded-xl border border-border bg-card/40 p-4 text-xs">
          <h3 className="mb-2 text-sm font-medium">Build</h3>
          <div className="grid grid-cols-2 gap-y-1.5">
            <span className="text-muted-foreground">Version</span><span className="text-right font-mono">{version ? `v${version}` : "—"}</span>
            <span className="text-muted-foreground">Template</span><span className="text-right font-mono">{project.template ?? "—"}</span>
            <span className="text-muted-foreground">Status</span><span className="text-right"><StatusPill status={project.status} /></span>
            <span className="text-muted-foreground">Fix iterations</span><span className="text-right font-mono">{project.fix_iteration}</span>
            <span className="text-muted-foreground">Assets</span><span className="text-right">{manifest ? <ProvenanceBadge provenance={manifest.provenance === "computed" ? (artifacts.find((a) => a.name.startsWith("assets/"))?.provenance ?? "computed") : manifest.provenance} /> : "—"}</span>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {source && <a href={contentUrl(source.id, true)} className={cn(buttonVariants({ size: "sm", variant: "outline" }), "gap-1")}><Download className="size-3.5" />source.zip</a>}
            {bundle && <a href={contentUrl(bundle.id, true)} className={cn(buttonVariants({ size: "sm", variant: "outline" }), "gap-1")}><Download className="size-3.5" />release bundle</a>}
            <Link href={`/projects/${id}/artifacts`} className={cn(buttonVariants({ size: "sm", variant: "ghost" }))}>All artifacts →</Link>
          </div>
        </section>

        <section className="rounded-xl border border-border bg-card/40 p-4 text-xs">
          <h3 className="mb-2 flex items-center gap-2 text-sm font-medium">QA
            {report && <span className={cn("rounded px-1.5 py-0.5 text-[10px] uppercase", report.verdict === "pass" ? "bg-emerald-500/15 text-emerald-300" : "bg-rose-500/15 text-rose-300")}>{report.verdict} · v{report.build_version}</span>}
          </h3>
          {report ? (
            <>
              <div className="mb-2 text-muted-foreground">{report.summary.passed}/{report.summary.checks} checks · {report.unit_tests.passed}/{report.unit_tests.total} unit tests · {((report.metrics.duration_ms ?? 0) / 1000).toFixed(0)}s playtest</div>
              {report.visual_review && (
                <div className="mb-3 rounded-lg border border-border bg-background/40 p-2.5">
                  <div className="mb-1 flex items-center gap-1.5 font-medium">
                    {report.visual_review.matches_request ? <CheckCircle2 className="size-3.5 text-emerald-400" /> : <XCircle className="size-3.5 text-rose-400" />}
                    Visual review · {report.visual_review.quality_score}/10
                    <span className="ml-auto truncate text-muted-foreground">{report.visual_review.observed_genre}</span>
                  </div>
                  <p className="text-muted-foreground">{report.visual_review.summary}</p>
                  {report.visual_review.requirement_checks.length > 0 && (
                    <ul className="mt-1.5 space-y-0.5">
                      {report.visual_review.requirement_checks.map((r, i) => (
                        <li key={i} className={cn("font-mono text-[11px]", r.startsWith("OK") ? "text-emerald-300/90" : "text-amber-300/90")}>{r}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              <div className="space-y-1">
                {report.checks.map((c) => (
                  <div key={c.id} className="flex items-start gap-1.5" title={c.details}>
                    {c.status === "pass" ? <CheckCircle2 className="mt-px size-3.5 shrink-0 text-emerald-400" /> : c.status === "warn" ? <ShieldAlert className="mt-px size-3.5 shrink-0 text-amber-300" /> : <XCircle className="mt-px size-3.5 shrink-0 text-rose-400" />}
                    <span className="font-mono">{c.id}</span><span className="ml-auto max-w-[55%] truncate text-right text-muted-foreground">{c.details}</span>
                  </div>
                ))}
              </div>
            </>
          ) : <div className="text-muted-foreground">QA has not run yet.</div>}
        </section>

        <section className="rounded-xl border border-border bg-card/40 p-4 text-xs">
          <h3 className="mb-2 text-sm font-medium">Deployments</h3>
          {(project.releases ?? []).length === 0 && <div className="text-muted-foreground">Not released yet.</div>}
          {(project.releases ?? []).map((r) => (
            <div key={r.id} className="mb-2 rounded-md border border-border/60 p-2">
              <div className="flex items-center gap-2">
                <Globe className={cn("size-3.5", r.is_public ? "text-emerald-300" : "text-muted-foreground")} />
                <span className="font-mono">{r.provider}</span>
                <span className={cn(r.status === "succeeded" ? "text-emerald-300" : r.status === "failed" ? "text-rose-300" : "text-muted-foreground")}>{r.status}</span>
                <span className="ml-auto text-muted-foreground">v{r.build_version}</span>
              </div>
              <div className="mt-1 text-muted-foreground">{r.is_public ? "Publicly deployed" : r.provider === "local_preview" ? "Local preview only (not a public deployment)" : "Not publicly reachable"}</div>
              {r.url && <a href={r.url} target="_blank" rel="noreferrer" className="mt-0.5 block truncate font-mono text-violet-300 hover:underline">{r.url}</a>}
              {(r.details as any)?.error && <div className="mt-0.5 text-rose-300">{String((r.details as any).error)}</div>}
            </div>
          ))}
        </section>

        {shots.length > 0 && (
          <section className="rounded-xl border border-border bg-card/40 p-4 text-xs">
            <h3 className="mb-2 text-sm font-medium">Playtest screenshots</h3>
            <div className="grid grid-cols-3 gap-2">
              {shots.map((s) => (
                <Link key={s.id} href={`/projects/${id}/artifacts?a=${s.id}`} title={s.name.split("/").pop()}>
                  <img src={contentUrl(s.id)} alt={s.name} loading="lazy" className="aspect-[2/3] w-full rounded border border-border object-cover hover:border-violet-400/50" />
                </Link>
              ))}
            </div>
          </section>
        )}
      </aside>
    </div>
  );
}
