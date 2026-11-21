"use client";
import { cn } from "@/lib/utils";

function colorize(json: string) {
  return json.replace(/("(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+\-]?\d+)?)/g, (m) => {
    let cls = "text-amber-200/90";
    if (/^"/.test(m)) cls = /:$/.test(m) ? "text-violet-300" : "text-emerald-200/90";
    else if (/true|false/.test(m)) cls = "text-sky-300";
    else if (/null/.test(m)) cls = "text-zinc-500";
    return `<span class="${cls}">${m.replace(/</g, "&lt;")}</span>`;
  });
}

export function JsonView({ data, className }: { data: unknown; className?: string }) {
  const text = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  const safe = (text ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
  return (
    <pre className={cn("gf-scroll overflow-auto rounded-lg border border-border bg-black/30 p-3 font-mono text-[11.5px] leading-relaxed", className)}
      dangerouslySetInnerHTML={{ __html: typeof data === "string" ? safe : colorize(safe) }} />
  );
}
