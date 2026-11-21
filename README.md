# GameForge — an autonomous game software factory

Submit a natural-language game idea. A workforce of eleven specialised agents writes the spec, plans the
production, designs mechanics, levels and art, generates assets, assembles a Phaser game, type-checks, unit-tests
and **plays it in a real browser**, routes bugs back to the agent responsible, and releases a playable build.
All of it runs in the background on durable workers. The control room shows every task, artifact, tool call and log
as it happens.

```
request ─▶ Spec ─▶ Architect ─▶ ┌ Game Designer ─▶ Mechanics ───────┐
                                ├ Art Director  ─▶ Asset Generator ─┼─▶ Assembly ─▶ QA ─▶ [approval] ─▶ Release ─▶ ▶ play
                                └ Level Designer ─▶ Level Generator ┘          ▲      │
                                                                               └ fix loop (bugs → owning agents)
```

## Quick start

Requirements: Docker (with Compose). Docker Desktop on macOS works.

```bash
cp .env.example .env          # optionally add ANTHROPIC_API_KEY / OPENAI_API_KEY
make up                       # builds the sandbox image + api, 2 workers, web, postgres, s3
open http://localhost:3300    # dashboard          (API docs: http://localhost:8800/docs)
```

Host ports default to **3300** (web), **8800** (API), **55432** (Postgres) and **58333** (S3). They were chosen to
avoid ports already in use on the development machine. Change them via `WEB_HOST_PORT`, `API_HOST_PORT`,
`POSTGRES_HOST_PORT` and `S3_HOST_PORT`. If you change the API port, also set `PUBLIC_API_URL`,
`NEXT_PUBLIC_API_URL` and `CORS_ORIGINS`.

Then click **Create new game**, pick an example (for example *Reef Pop*), and submit. You land back on the
dashboard right away. Open the job to watch the DAG fill in live, click any agent to inspect it, browse the
artifacts, and play the game on the **Play** tab once Assembly finishes. A full run takes about 1–2 minutes
without LLM keys; QA's browser playtest is the longest step. Run several jobs at once: workers share the queue.

### Local development (without containerising the app)

```bash
make infra sandbox-image      # postgres + s3 in docker, build the sandbox image
make api                      # terminal 1 (applies migrations)
make worker                   # terminal 2 (start as many as you like)
make web                      # terminal 3
```

## Environment variables

See `.env.example` for the full list. Key ones:

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `auto` | `anthropic` / `openai` (any OpenAI-compatible endpoint) / `deterministic`; `auto` picks whichever key is set |
| `ANTHROPIC_API_KEY`, `LLM_MODEL` | –, `claude-opus-5-5` | Claude provider (official SDK; structured outputs and the server-side refusal fallback) |
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_LLM_MODEL` | – | OpenAI-compatible chat provider |
| `IMAGE_PROVIDER`, `IMAGE_MODEL`, `IMAGE_API_KEY`, `IMAGE_BASE_URL` | `auto`, `gpt-image-1` | Image generation; falls back to the procedural renderer |
| `SANDBOX_MODE` | `docker` | `docker` (isolated) or `local` (dev-only subprocess, **not** isolated) |
| `SANDBOX_CPUS`, `SANDBOX_MEMORY`, `SANDBOX_TIMEOUT_SECONDS` | `2`, `2g`, `600` | Sandbox limits |
| `WORKER_CONCURRENCY`, `WORKER_REPLICAS`, `LEASE_SECONDS` | `4`, `2`, `90` | Throughput and crash recovery |
| `MAX_FIX_ITERATIONS` | `3` | QA correction loops before a project fails |
| `DEPLOY_PROVIDER` | `local` | `local` preview, `vercel` (`VERCEL_TOKEN`, `VERCEL_TEAM_ID`), `s3` (`DEPLOY_S3_BUCKET`, `DEPLOY_S3_PUBLIC_BASE_URL`) |
| `DATABASE_URL`, `S3_*` | compose services | Postgres and any S3-compatible store |

Secrets come only from the environment. The API reports only whether each secret is set, and the UI shows missing
configuration as notices.

## What is implemented

**Orchestration.** A durable Postgres queue (`SELECT … FOR UPDATE SKIP LOCKED`), task leases with heartbeats, and
reclaim of tasks from dead workers. The architect's plan is expanded into a DAG, independent branches run in
parallel, and runs are prioritised by stage. Also: exponential-backoff retries, idempotency keys, cancellation, a
manual approval gate, manual retry, and owner-routed fix loops with superseding of stale tasks. See
`docs/architecture.md`.

**Agent harness.** Per-agent context assembly, a tool registry with role permissions, and recorded tool calls with
secrets redacted. Also: token, cost, call and image budgets, task timeouts, Pydantic-validated structured outputs
with repair re-prompts, versioned artifacts with provenance and validation status, project memory, and live logs.

**Agents.** All eleven, each with an LLM strategy and a clearly labelled deterministic strategy. The Mechanics agent
writes `hooks.ts` against a typed extension API and type-checks it in the sandbox (LLM output gets repair loops).

**Assets.** A pluggable image provider: the OpenAI Images API, or a procedural Pillow renderer labelled
`procedural`. Processing covers trim/square, circular masks for bubbles, cover-fit backgrounds, transparency and
dimension validation, PNG/JPEG optimisation, and a bubble sprite sheet with atlas.

**Runtime (`packages/runtime`).** A Phaser 3 framework: scene flow (boot/menu/play/result), responsive scaling,
synthesised WebAudio SFX, scoring with combos, lives, save state, pause, menus, game-over and victory screens, and a
QA TestBridge. The complete **Bubble Pop** plugin has hex grid, wall bounces, snapping, match-3, floating drops,
ceiling descent, next-bubble/swap, an aim guide, bomb/rainbow/lightning/fireball power-ups, stones, star ratings,
particles and tweens. It has 21 unit tests.

**QA.** Static analysis, Vitest (runtime + generated level validation + hook contract tests), and a Playwright
playtest in sandboxed Chromium with 16 playtest checks and screenshots. QA routes bugs to the owning agents.

**Release.** QA verdict verification, a release bundle, and deploy adapters (local preview, S3 static site, Vercel).
A deployment is reported as public only after its URL is verified reachable. Local previews are always labelled
"not a public deployment".

**Versioning.** Every build is committed to a per-project git repository (commit SHA in `build-manifest.json`),
plus `source.zip`.

**UI.** Seven screens: dashboard, new request, live control room (React Flow DAG plus event feed), execution
inspector, artifact explorer with version history and image gallery, game preview with QA/deploy status and
screenshots, and agent/harness configuration.

## Integrations that need credentials

| Integration | Status |
|---|---|
| Anthropic Claude (`ANTHROPIC_API_KEY`) | Implemented with the official SDK (structured JSON-schema output, effort, refusal fallback). **Not exercised in this build: no key was available.** |
| OpenAI-compatible chat (`OPENAI_API_KEY`) | Implemented over HTTP (`response_format: json_schema`). Not exercised live. |
| OpenAI Images (`OPENAI_API_KEY` / `IMAGE_API_KEY`) | Implemented (`/images/generations`, transparent backgrounds). Not exercised live. |
| Vercel (`VERCEL_TOKEN`) | Implemented (v13 deployments with inline files, readiness polling, reachability probe). Not exercised live. |
| S3 static hosting (`DEPLOY_S3_*`) | Implemented with a reachability check. Not exercised live. |

Without credentials, the deterministic and procedural strategies run the full pipeline end to end. Their artifacts
are labelled `deterministic` or `procedural`, never `ai`.

## Automated tests (results from this build)

| Suite | Command | Result |
|---|---|---|
| Backend unit | `make test-unit` | **64 passed** (level generator/validator across all patterns and seeds, spec parsing, plan validation, schema conversion, image processing, bug routing) |
| Runtime unit | `make test-runtime` | **21 passed** (hex grid, physics, matching, power-ups, planner, scoring) and a clean `tsc` |
| Integration | `make test-integration` | **5 passed in 64s** (exclusive concurrent claims, lease expiry reclaim, reclaim-after-cancel, cancellation, full pipeline with an injected defect → fix loop → QA pass → release) |
| Generated game, per project | run by the QA agent | e.g. Reef Pop: 46/46 unit tests, 18/18 checks (16 playtest + typecheck + unit tests) |
| Web | `make lint`, `npm run build` | clean |

Manual end-to-end verification covered:
* two concurrent projects;
* a worker killed mid-QA (task reclaimed after lease expiry and completed as attempt 2);
* both QA self-test defects (`hooks_type_error`, `level_floating`) caught, routed and fixed;
* the approval gate;
* the full Docker Compose stack.

## Known limitations

* Only the **Bubble Pop** template has a complete generation pipeline. Brick Breaker, Match Three, Endless Runner
  and Platformer requests are mapped to Bubble Pop, and the architect records this in `architecture.md`. The
  runtime's `GenrePlugin` interface is the extension point.
* The LLM, image and hosting provider integrations have not been run against live accounts (see the table above).
* Reference images are stored as artifacts but not yet passed to the Art Director or image models.
* The `victory` playtest check reaches the final level's end state with an explicit debug control
  (`debugClearBoard`), and the report records this. Levels 1–3 are cleared by the bot through real input.
* Workers need the Docker socket to start sandboxes, which is a privileged host capability. In production use a
  rootless or remote Docker daemon, gVisor, or Firecracker (for example, a sandbox service).
* Single tenant: there is no authentication or authorisation on the API/UI yet.
* Audio is synthesised SFX only (no music track). Web fonts load from Google Fonts when online, otherwise a system
  font stack is used.

## Recommended next milestones

1. Run with real Claude and image keys. Add evals for spec, design and hooks quality, plus prompt caching across
   agent calls.
2. Brick Breaker and Match Three plugins + templates, with agent strategies per genre.
3. Multimodal Art Director: reference images in, a vision-model QA pass on screenshots out (visual defect
   detection).
4. A stronger QA bot (search-based solver) to certify every level winnable within its shot limit.
5. Auth, multi-tenant projects, per-tenant budgets and a cost dashboard.
6. Harden the sandbox (gVisor/Firecracker, egress allow-list for dependency installs, dependency scanning).
7. Temporal or Vercel Workflow as an alternative orchestration backend behind the same orchestrator interface.

## Repository layout

```
backend/            FastAPI API, orchestrator, workers, harness, agents, providers, sandbox executor, alembic, tests
packages/runtime/   @gameforge/runtime — Phaser 3 framework + bubble-pop plugin (+ unit tests)
packages/templates/ Vite game templates instantiated by the Assembly agent
qa/                 Playwright playtest driven by the QA agent inside the sandbox
sandbox/            Isolated build/test image (Node, Vite, TS, Vitest, Playwright/Chromium)
web/                Next.js + Tailwind + shadcn/ui + React Flow control room
infra/              S3 gateway configuration
docs/               architecture.md, api.md, events.md
```
