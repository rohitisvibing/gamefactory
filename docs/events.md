# Event schema

Every state change is persisted to the `events` table first, then fanned out with Postgres `NOTIFY`.
The UI's live views are driven exclusively by these events plus REST reads of persisted state.

```json
{
  "seq": 1234,
  "event_type": "agent.completed",
  "project_id": "proj_abb959ac8421",
  "agent_id": "asset_gen",
  "task_id": "task_c1d3a0b407dd",
  "timestamp": "2026-11-21T15:20:58.380Z",
  "payload": { "artifact_ids": ["art_..."], "message": "Generated 13 assets via procedural (procedural); 1 sprite sheet" }
}
```

Stream: `GET /api/events/stream?project_id=<id>&after=<seq>` (SSE, event name `gameforge`, `id` = seq; the
standard `Last-Event-ID` header resumes after reconnects). History: `GET /api/projects/{id}/events?after=<seq>`.

| event_type | payload |
|---|---|
| `project.created` | title, genre |
| `project.status_changed` | status, error |
| `task.created` | name, stage, kind (`normal`/`fix`), iteration, depends_on, agent_name |
| `task.ready` | name, approved?, manual_retry? |
| `task.awaiting_approval` | name |
| `agent.started` | name, attempt, worker, iteration |
| `agent.progress` | message, pct |
| `agent.log` | level, message |
| `tool.called` | tool, status (`ok`/`error`), duration_ms |
| `artifact.created` | artifact_id, name, type, version, provenance, size, validation_status |
| `agent.completed` | name, message, artifact_ids, duration_s, verdict |
| `agent.retrying` | name, error/reason, attempt, retry_in_s |
| `agent.failed` | name, error, attempt |
| `task.cancelled` | name, superseded? |
| `orchestrator.plan_expanded` | tasks |
| `orchestrator.fix_loop` | iteration, owners, bugs, fix_task_ids, assembly_task_id, qa_task_id / exhausted |
| `release.deployed` | provider, status, url, is_public, build_version |
