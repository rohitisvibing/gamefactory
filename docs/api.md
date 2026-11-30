# API

Interactive OpenAPI docs: `http://localhost:8800/docs` (Swagger) and `/openapi.json`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/projects` | Submit a game request (returns immediately; work runs in the background) |
| GET | `/api/projects` | List projects with task status counts |
| GET | `/api/projects/{id}` | Project, releases, cost and token totals |
| GET | `/api/projects/{id}/graph` | DAG nodes (tasks) + edges (dependencies, artifact handoffs) |
| GET | `/api/projects/{id}/tasks/{task_id}` | Inspector: input/output artifacts, tool calls, logs, retry history |
| POST | `/api/projects/{id}/tasks/{task_id}/retry` | Manually retry a failed task (resumes the project) |
| POST | `/api/projects/{id}/cancel` | Cancel a project |
| POST | `/api/projects/{id}/approve` | Approve release (when manual approval is enabled) |
| POST | `/api/projects/{id}/references` | Upload a reference image (multipart `file`) |
| GET | `/api/projects/{id}/artifacts?all_versions=&prefix=` | Artifacts (latest per name, or every version) |
| GET | `/api/projects/{id}/events?after=` | Persisted event history |
| GET | `/api/projects/{id}/releases` | Deployment records |
| GET | `/api/artifacts/{id}` | Artifact metadata + version history |
| GET | `/api/artifacts/{id}/content?download=1` | Artifact bytes |
| GET | `/api/events/stream?project_id=&after=` | Server-Sent Events |
| GET | `/api/events?limit=` | Recent events (all projects) |
| GET | `/api/dashboard` | Factory metrics |
| GET | `/api/system/status` | Provider / sandbox / worker / storage health and configuration notices |
| GET | `/api/agents` | Agent registry with tool permissions |
| GET/PUT | `/api/settings`, `/api/settings/{key}` | Non-secret runtime config: `agent_models`, `tool_permissions`, `retry_policy`, `budgets`, `worker`, `templates` |
| GET | `/play/{id}/{version}/{path}` · `/play/{id}/latest` | Local preview hosting of builds |

Example:

```bash
curl -X POST localhost:8800/api/projects -H 'content-type: application/json' -d '{
  "title": "Lantern Knight",
  "description": "A side-scrolling pixel-art platformer: a knight with a lantern explores a haunted castle. Double jump, ghosts, soul gems, a boss at the end of level 3. 3 levels.",
  "genre": "auto",
  "difficulty": "normal",
  "require_approval": false,
  "inject_defect": "none"
}'
```
