# GameForge architecture

```
┌────────────── Web UI (Next.js, React Flow) ──────────────┐
│ Dashboard · New request · Control room · Inspector ·      │
│ Artifact explorer · Game preview · Agents & harness       │
└───────────────▲──────────────────────────┬───────────────┘
        SSE (/api/events/stream)     REST (/api/*)
┌───────────────┴──────────────────────────▼───────────────┐
│ API (FastAPI)  — never executes generated code            │
│  projects · graph · tasks · artifacts · events · settings │
│  /play/{project}/{version}/…  (local preview hosting)     │
└───────────────┬──────────────────────────────────────────┘
                │ Postgres: projects, tasks(=queue), task_dependencies,
                │ artifacts, tool_calls, task_logs, events, releases, settings
┌───────────────▼──────────────────────────────────────────┐
│ Workers (N processes × concurrency)                       │
│  claim (SKIP LOCKED) → lease + heartbeat → AgentHarness   │
│  → agent.run(ctx) → orchestrator.on_success/on_failure    │
└──────┬───────────────────────┬───────────────────┬───────┘
       │ S3 (artifacts, builds) │ Docker: sandbox    │ LLM / image / deploy providers
       ▼                        ▼  containers        ▼
```

## Orchestration engine (`backend/gameforge/orchestrator`)

* **Durable queue**: the `tasks` table *is* the queue. Workers claim with
  `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1)`, ordered by stage priority, so concurrent
  workers never double-claim and in-flight projects finish before new ones hog workers.
* **Leases**: a claimed task gets `lease_until = now() + LEASE_SECONDS`; a heartbeat thread extends it.
  Every worker periodically runs `reclaim_expired()`: tasks whose worker died return to `ready` (or fail once
  attempts are exhausted). Verified by killing a worker mid-QA: the task resumed on another worker as attempt 2.
* **DAG**: `task_dependencies` edges. `promote()` moves `pending` tasks whose parents all `succeeded` to `ready`
  (or `awaiting_approval` for release when manual approval is on). The intake DAG (`spec → architect`) is created
  with the project; the architect's validated production plan is **expanded into tasks** by the orchestrator.
* **Retries**: exponential backoff (5s → 120s), per-agent `max_attempts` (settings), non-retryable error classes
  (budget, permission, invalid inputs, refusals).
* **Fix loops**: any agent may return `needs_fix` + owner-tagged bugs (QA after a failed playtest, Assembly after
  a failed type-check). The orchestrator creates `fix` tasks for the owning agents, then a new Assembly and a new QA
  task, supersedes stale downstream tasks, and re-points Release at the new QA task. Capped by
  `MAX_FIX_ITERATIONS`; exhaustion fails the project honestly.
* **Cancellation**: pending tasks are cancelled; running tasks get `cancel_requested`, observed by the heartbeat
  and checked by the harness between tool calls.
* **Idempotency**: `idempotency_key = project:key:iteration:kind` is unique; artifacts are versioned per name.

## Agent harness (`backend/gameforge/harness`)

Every task runs inside an `AgentContext`:

| Concern | Implementation |
|---|---|
| Context | original request, spec, explicitly resolved input artifacts (recorded per task), project memory notes, bug reports for fix tasks |
| Tool registry | `harness/tools.py`; role-based allow-lists (editable in settings); every call recorded as a `ToolCall` row + `tool.called` event, arguments summarised and secrets redacted |
| Budgets | per-task LLM calls / tokens / USD, per-project USD, images per task — checked before every LLM/image call |
| Output validation | Pydantic schemas (`schemas/game.py`) for structured LLM output with up to 2 repair re-prompts; every artifact carries a validation status |
| Timeouts & cancellation | task deadline + cancel flag checked at each tool boundary; sandbox runs have hard wall-clock limits |
| Strategy | `llm` when a provider is configured, otherwise the clearly labelled `deterministic` strategy |
| Logs | `task_logs` + `agent.log`/`agent.progress` events |

Agents never message each other. They read artifacts by name (resolved to concrete id+version at run time,
shown in the inspector as *input artifacts*) and publish new artifact versions.

## Agents (`backend/gameforge/agents`)

| Agent | Inputs | Outputs |
|---|---|---|
| Spec | request | `game-spec.json`, `feature-list.json`, `acceptance-criteria.json` |
| Architect | spec | `architecture.md`, `production-plan.json`, `dependency-graph.json` (→ DAG expansion) |
| Game Designer | spec | `game-design.md`, `game-design.json` |
| Art Director | spec | `art-direction.json`, `asset-prompts.json` |
| Level Designer | spec | `level-design.json` |
| Mechanics | spec, design | `mechanics-config.json`, `hooks.ts` (type-checked in the sandbox) |
| Asset Generator | art direction, prompts | `assets/*.png/jpg`, `assets/bubbles.png` sprite sheet, `asset-manifest.json` |
| Level Generator | level design, design | `levels.json`, `level-validation-report.json` |
| Assembly | all of the above | `source/*`, `source.zip`, `build.zip`, `build-manifest.json`, build logs, git commit |
| QA | source, build, acceptance criteria | `test-report.json`, `bug-report.json`, `qa/v*/screenshots/*` |
| Release | QA-approved build | `release-bundle.zip`, `release-notes.md`, `release-summary.json`, `releases` rows |

## Game runtime (`packages/runtime`)

Phaser 3.90 + TypeScript. `core/` holds the reusable shell (scene flow, responsive scaling, synthesised audio,
scoring/combos, lives, save state, menus, pause, result screens, TestBridge). `plugins/bubble-pop/` is the genre
plugin: pure, unit-tested logic (`grid.ts`, `physics.ts`) plus the Phaser scene. New genres are added as plugins
implementing `GenrePlugin` and a matching template under `packages/templates/`.

Agents generate **data and typed modules**, not free-form code: `game.json`, `levels.json` and `hooks.ts`
(implementing `BubblePopHooks`). The runtime sanitises hook return values and isolates hook exceptions.

## Isolation (`backend/gameforge/sandbox/executor.py`)

Generated code is only executed in the `gameforge-sandbox` image (Node 24, Vite, TypeScript, Vitest,
Playwright/Chromium). Per run: fresh container, workspace copied in with `put_archive` (no host bind mounts),
`network_mode=none`, CPU/memory/PID limits, all capabilities dropped, `no-new-privileges`, non-root user, hard
timeout; outputs copied back and extracted with path-traversal/symlink protection. Orphaned containers from
crashed workers are pruned at worker start.

## QA

1. `tsc --noEmit` (static analysis), 2. Vitest (runtime unit tests, generated level validation, hook contract
tests), 3. Playwright playtest of the production build in headless Chromium: real pointer/keyboard input,
a shot-planning bot clears level 1 and sample levels, verifies scoring, pops, level transition, pause, every level
loads with no floating bubbles, game over by playing badly, victory, console errors, FPS, mobile viewport.
Failures become owner-tagged bugs routed by the orchestrator.
