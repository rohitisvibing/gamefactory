import { Suspense } from "react";
import { ArtifactExplorer } from "@/components/views/artifacts";

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading artifacts…</div>}>
      <ArtifactExplorer />
    </Suspense>
  );
}
