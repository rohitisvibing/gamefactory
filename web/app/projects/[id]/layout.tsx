import { Suspense } from "react";
import { ProjectFrame } from "@/components/gf/project-context";

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading project…</div>}>
      <ProjectFrame>{children}</ProjectFrame>
    </Suspense>
  );
}
