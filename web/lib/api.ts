export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8800").replace(/\/$/, "");

export type ProjectStatus = "queued" | "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";
export type TaskStatus =
  | "pending" | "ready" | "running" | "succeeded" | "failed" | "cancelled" | "awaiting_approval" | "superseded";

export type Release = {
  id: string; build_version: number; provider: string; status: string; is_public: boolean; url: string | null;
  details: Record<string, unknown>; created_at: string;
};

export type Project = {
  id: string; title: string; request: string; genre: string; theme: string; difficulty: string; platform: string;
  options: Record<string, any>; status: ProjectStatus; template: string | null; fix_iteration: number; approved: boolean;
  summary: { play_url?: string; public_url?: string | null; build_version?: number; qa?: Record<string, number> };
  error: string | null; memory: { notes?: { agent: string; note: string }[] }; created_at: string; updated_at: string;
  started_at: string | null; completed_at: string | null; duration_s: number | null;
  task_counts: Record<string, number>; agents?: Record<string, string>; cover?: string | null; releases?: Release[]; cost_usd?: number; tokens?: number;
};

export type ArtifactRef = { id: string; name: string; type: string; version: number; provenance: string };

export type GraphNode = {
  id: string; agent: string; agent_name: string; name: string; stage: string; kind: string; status: TaskStatus;
  attempt: number; max_attempts: number; iteration: number; fix_of: string | null; output: Record<string, any>;
  error: string | null; error_history: { attempt: number; error: string; at: string }[]; worker_id: string | null;
  tokens_in: number; tokens_out: number; cost_usd: number; created_at: string; started_at: string | null;
  finished_at: string | null; duration_s: number | null; output_summary: string | null; verdict: string | null;
  strategy: string | null; artifacts: ArtifactRef[]; latest_log: string | null; tool_calls: number;
};
export type GraphEdge = { id: string; source: string; target: string; artifacts: string[]; data_only?: boolean };
export type Graph = { nodes: GraphNode[]; edges: GraphEdge[]; last_event_seq: number };

export type Artifact = {
  id: string; project_id: string; task_id: string | null; agent: string; type: string; name: string; version: number;
  storage_key: string; content_type: string; size: number; sha256: string; validation_status: string;
  validation_notes: string[]; provenance: string; metadata: Record<string, any>; created_at: string; versions?: any;
};

export type ToolCall = {
  id: string; tool: string; args: Record<string, unknown>; result: Record<string, unknown>; status: string;
  duration_ms: number; attempt: number; started_at: string;
};
export type TaskLog = { id: number; level: string; message: string; attempt: number; ts: string };

export type TaskDetail = Omit<GraphNode, "artifacts"> & {
  input: Record<string, any>; tool_calls: ToolCall[]; logs: TaskLog[]; artifacts: Artifact[];
  input_artifacts: Artifact[]; dependencies: string[]; timeout_seconds: number; priority: number; lease_until: string | null;
};

export type GFEvent = {
  seq: number; event_type: string; project_id: string | null; agent_id: string | null; task_id: string | null;
  timestamp: string; payload: Record<string, any>;
};

export type SystemStatus = {
  llm: { provider: string; model: string | null; configured: boolean };
  images: { provider: string; model: string; configured: boolean };
  sandbox: { mode: string; available: boolean; isolated: boolean; message: string; image?: string };
  deploy: { provider: string; configured: boolean; message: string; public: boolean };
  storage: { ok: boolean; bucket: string };
  workers: { id: string; hostname: string; concurrency: number; active_tasks: number; last_seen: string }[];
  queue: { ready: number; running: number };
  issues: { severity: "warning" | "error"; component: string; message: string }[];
};

export type Dashboard = {
  projects_total: number; projects_by_status: Record<string, number>; active_jobs: number; completed: number;
  failed: number; avg_generation_seconds: number | null; worker_capacity: number; running_tasks: number;
  utilization: number; total_cost_usd: number; total_tokens: number; artifacts_total: number;
  agents: { agent: string; name: string; running: number; succeeded: number; failed: number; busy_seconds: number; total: number }[];
};

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { ...(init?.body && !(init.body instanceof FormData) ? { "content-type": "application/json" } : {}), ...init?.headers },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {}
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

export const contentUrl = (artifactId: string, download = false) =>
  `${API_URL}/api/artifacts/${artifactId}/content${download ? "?download=1" : ""}`;
