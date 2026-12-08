import { Suspense } from "react";
import { ProjectFrame } from "@/components/gf/project-context";

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={null}>
      <ProjectFrame>{children}</ProjectFrame>
    </Suspense>
  );
}
