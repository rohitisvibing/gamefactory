"use client";
import { useParams } from "next/navigation";
import { useProject } from "@/components/gf/project-context";
import { TaskInspector } from "@/components/gf/task-inspector";

export function TaskPage() {
  const { taskId } = useParams<{ taskId: string }>();
  const { id, subscribe } = useProject();
  return <div className="page pb-24"><TaskInspector key={taskId} projectId={id} taskId={taskId} subscribe={subscribe} full /></div>;
}
