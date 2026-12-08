"use client";
import { cn } from "@/lib/utils";

function colorize(json: string) {
  return json.replace(/("(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+\-]?\d+)?)/g, (m) => {
    let cls = "text-[#8a4b00]";
    if (/^"/.test(m)) cls = /:$/.test(m) ? "font-semibold text-foreground" : "text-[#2b5f4b]";
    else if (/true|false/.test(m)) cls = "text-[#8a4b00]";
    else if (/null/.test(m)) cls = "text-muted-foreground";
    return `<span class="${cls}">${m.replace(/</g, "&lt;")}</span>`;
  });
}

export function JsonView({ data, className }: { data: unknown; className?: string }) {
  const text = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  const safe = (text ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
  return (
    <pre className={cn("overflow-auto rounded bg-card p-4 font-mono text-sm leading-relaxed", className)}
      dangerouslySetInnerHTML={{ __html: typeof data === "string" ? safe : colorize(safe) }} />
  );
}
