import { Suspense } from "react";
import { ArtifactExplorer } from "@/components/views/artifacts";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <ArtifactExplorer />
    </Suspense>
  );
}
