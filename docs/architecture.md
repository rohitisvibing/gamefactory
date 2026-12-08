# GameForge architecture

```
┌────────────── Web UI (Next.js) ──────────────────────────┐
│ Home · Workflow · Play · Files · Settings ·               │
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
| LLM requirement | Every design and code agent needs an LLM; without a provider the spec agent fails the project with a clear error (there is no template fallback) |
| Logs | `task_logs` + `agent.log`/`agent.progress` events |

Agents never message each other. They read artifacts by name (resolved to concrete id+version at run time,
shown in the inspector as *input artifacts*) and publish new artifact versions.

## Agents (`backend/gameforge/agents`)

| Agent | Inputs | Outputs |
|---|---|---|
| Spec | request | `game-spec.json` (genre, mechanics, controls, must-haves, ...), `feature-list.json`, `acceptance-criteria.json` |
| Architect | spec | `architecture.md` (scenes/modules for this game), `production-plan.json`, `dependency-graph.json` (→ DAG expansion) |
| Game Designer | spec, architecture | `game-design.md`, `game-design.json`: resolution, physics, controls, entities, rules, every level, screens, feel, asset list |
| Art Director | spec, design | `art-direction.json`, `asset-prompts.json` (one prompt per asset in the design) |
| Asset Generator | art direction, prompts | `assets/*.png/jpg` (cut out, fitted, validated), `asset-manifest.json` |
| Gameplay Engineer | spec, design, architecture | `game-code.json` + `game-src/**`: the game's entire TypeScript source, verified in the sandbox (strict tsc, unit tests, build, playtest) and repaired before publishing |
| Assembly | code, assets | `source/*`, `source.zip`, `build.zip`, `build-manifest.json`, build logs, git commit |
| QA | source, build, spec, design | `test-report.json`, `bug-report.json`, `visual-review.json`, `qa/v*/screenshots/*` |
| Release | QA-approved build | `release-bundle.zip`, `release-notes.md`, `release-summary.json`, `releases` rows |

DAG: `spec → architect → designer → {art_director → asset_gen, gameplay} → assembly → qa → release`.

## No fixed engine

There is no genre template or pre-built gameplay. Every game's scenes, entities, rules, levels, controls, HUD and
screens are written by the Gameplay Engineer for that request, in TypeScript on Phaser 3.90. The only shared code is
`packages/kit` (`@gameforge/kit`), a deliberately thin layer: `boot()` (Phaser config, scaling, renderer), generated
asset preloading, `button`/`label`/`overlay`, synthesised `sfx`, `saveData`/`loadData`, and the QA TestBridge.
`packages/kit/CONTRACT.md` is the contract every game follows (statuses, `report()`, declared controls, pause,
level/victory/game-over flow with button ids, `debugWin`/`debugLose`), and `packages/kit/example/` is a small
reference game used for few-shot guidance and the integration test. `packages/templates/game` is a generic Vite
project the assembly agent fills with the kit, the generated source and the art.

Generated code is policy-checked before it runs (allowed paths, imports limited to `phaser`, `@kit`, relative
modules and `vitest`; no network, storage, eval, or type-check suppression).

## Isolation (`backend/gameforge/sandbox/executor.py`)

Generated code is only executed in the `gameforge-sandbox` image (Node 24, Vite, TypeScript, Vitest,
Playwright/Chromium). Per run: fresh container, workspace copied in with `put_archive` (no host bind mounts),
`network_mode=none`, CPU/memory/PID limits, all capabilities dropped, `no-new-privileges`, non-root user, hard
timeout; outputs copied back and extracted with path-traversal/symlink protection. Orphaned containers from
crashed workers are pruned at worker start.

## QA

1. `tsc --noEmit` (strict), 2. Vitest (any unit tests the game ships), 3. a genre-agnostic Playwright playtest of
the production build in headless Chromium (`qa/playtest.mjs`): boot, assets, menu → start (real click), every
declared key and pointer gesture must change the reported state, 30 s of play with the declared controls, score or
progress changes, pause/resume with P/Esc, level complete → next level, victory, game over → restart (end screens
reached through the game's own `debugWin`/`debugLose`, recorded in the report), mobile viewport, console errors,
FPS. 4. A visual review: a multimodal model sees the screenshots with the user's request, spec, entities and
must-haves, and fails the build when it is not recognisably the requested game (wrong genre, missing mechanics or
entities, broken presentation). Failures become owner-tagged bugs (`gameplay` or `asset_gen`) routed by the
orchestrator; visual findings are sent to the Gameplay Engineer together with the screenshots.
