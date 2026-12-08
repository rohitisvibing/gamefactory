"use client";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { ExternalLink, Maximize2, RotateCcw } from "lucide-react";
import { api, API_URL, contentUrl, type Artifact } from "@/lib/api";
import { useProject } from "@/components/gf/project-context";
import { Button } from "@/components/ui/button";

type Report = { verdict: string; build_version: number; summary: Record<string, number>; unit_tests: { passed: number; total: number };
  checks: { id: string; status: string; details: string }[]; metrics: Record<string, number>;
  visual_review?: { matches_request: boolean; observed_genre: string; summary: string; quality_score: number;
    requirement_checks: string[] } | null };

const sentence = (s: string) => { const t = s.replaceAll("_", " "); return t.charAt(0).toUpperCase() + t.slice(1); };

/** Review lines look like "OK: …", "CODE: …" (confirmed in the source) or "MISSING: …". */
function parseRequirement(line: string) {
  const m = line.match(/^(OK|CODE|MISSING):\s*(.*)$/i);
  const kind = m?.[1].toUpperCase();
  return { ok: kind === "OK" || kind === "CODE", inCode: kind === "CODE", text: sentence(m?.[2] ?? line) };
}

function Mark({ ok }: { ok: boolean }) {
  return (
    <svg viewBox="0 0 16 16" role="img" aria-label={ok ? "Yes" : "No"} className={`mt-1 size-4 shrink-0 fill-none stroke-2 ${ok ? "stroke-foreground" : "stroke-destructive"}`}>
      <path d={ok ? "M2 8.5 6 12.5 14 3.5" : "M3 3 13 13M13 3 3 13"} />
    </svg>
  );
}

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
  const source = artifacts.find((a) => a.name === "source.zip");
  const bundle = artifacts.find((a) => a.name === "release-bundle.zip");

  if (!project) return null;
  const review = report?.visual_review;
  const failed = report?.checks.filter((c) => c.status === "fail") ?? [];
  const release = project.releases?.[0];
  return (
    <div className="page pb-24">
      {url ? (
        <>
          <div ref={frameBox} className="overflow-hidden rounded bg-black" style={{ height: "min(74vh, 56rem)" }}>
            <iframe key={nonce} src={url} title={project.title} className="h-full w-full" allow="fullscreen; autoplay" />
          </div>
          <div className="mt-6 flex flex-wrap items-center gap-x-8 gap-y-4">
            <Button variant="outline" onClick={() => frameBox.current?.requestFullscreen?.()}><Maximize2 />Full screen</Button>
            <button className="flex items-center gap-2" onClick={() => setNonce((n) => n + 1)}><RotateCcw className="size-4" />Restart</button>
            <a href={url} target="_blank" rel="noreferrer" className="flex items-center gap-2"><ExternalLink className="size-4" />Open in a new tab</a>
            <span className="text-muted-foreground md:ml-auto">{released ? (release?.is_public ? "Public" : "Local preview, not public") : "Not released: this build hasn’t passed QA"}</span>
          </div>
        </>
      ) : <p className="max-w-[60ch] text-xl">There’s nothing to play yet. The game appears here once it’s built. <Link className="link" href={`/projects/${id}`}>See how it’s going</Link></p>}

      {review && (
        <section className="mt-24">
          <h2 className="text-[2rem] leading-tight font-semibold">What you asked for</h2>
          <ul className="mt-8 grid gap-x-10 gap-y-4 md:grid-cols-2">
            {review.requirement_checks.map((r, i) => { const q = parseRequirement(r); return (
              <li key={i} className="flex gap-4"><Mark ok={q.ok} /><span className="min-w-0 break-words">{q.text}{q.inCode && <span className="text-muted-foreground"> Confirmed in the code, not on screen.</span>}</span></li>); })}
          </ul>
          <p className="mt-8 max-w-[72ch] text-muted-foreground">Reviewed by AI, {review.quality_score} out of 10. {review.summary}</p>
        </section>
      )}
      {report && (
        <details className="mt-10" open={failed.length > 0}>
          <summary className="link w-fit">{failed.length ? `${failed.length} of ${report.checks.length} checks failed` : `${report.summary.passed} of ${report.checks.length} checks passed`}</summary>
          <ul className="mt-6 space-y-4">{report.checks.map((c) => (
            <li key={c.id} className="flex gap-4"><Mark ok={c.status !== "fail"} /><span className="min-w-0"><span className="block font-semibold">{sentence(c.id)}{c.status === "warn" ? " (warning)" : ""}</span><span className="break-words text-muted-foreground">{c.details}</span></span></li>))}</ul>
        </details>
      )}
      {shots.length > 0 && (
        <section className="mt-24">
          <h2 className="text-[2rem] leading-tight font-semibold">Seen by QA</h2>
          <div className="mt-8 grid grid-cols-2 gap-6 sm:grid-cols-3 lg:grid-cols-5">{shots.map((x) => (
            <Link key={x.id} href={`/projects/${id}/artifacts?a=${x.id}`} aria-label={x.name.split("/").pop()}>
              { }
              <img src={contentUrl(x.id)} alt="" loading="lazy" className="aspect-square w-full rounded object-cover object-top" /></Link>))}</div>
        </section>
      )}
      {(source || bundle) && <p className="mt-16 flex flex-wrap gap-x-8 gap-y-2">
        {source && <a className="link" href={contentUrl(source.id, true)}>Download the source</a>}
        {bundle && <a className="link" href={contentUrl(bundle.id, true)}>Download the release</a>}
        {release?.url && release.is_public && <a className="link" href={release.url} target="_blank" rel="noreferrer">Open the public version</a>}
      </p>}
      {project.releases?.filter((r) => r.status === "failed").map((r) => <p key={r.id} className="mt-6 text-destructive">Publishing to {r.provider} failed. {String(r.details?.error ?? "")}</p>)}
    </div>
  );
}
