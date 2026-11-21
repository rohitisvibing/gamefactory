"use client";
import { useParams } from "next/navigation";
import { useProject } from "@/components/gf/project-context";
import { TaskInspector } from "@/components/gf/task-inspector";

export function TaskPage() {
  const { taskId } = useParams<{ taskId: string }>();
  const { id, subscribe } = useProject();
  return (
    <div className="mx-auto h-[calc(100vh-9.5rem)] max-w-5xl border-x border-border">
      <TaskInspector key={taskId} projectId={id} taskId={taskId} subscribe={subscribe} full />
    </div>
  );
}
