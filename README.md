# GameForge — an autonomous game software factory

Describe any 2D game in plain language. A workforce of nine specialised agents writes the spec, designs the game
(rules, entities, controls, levels, art list), generates the art, **writes the game's entire source code**,
type-checks, builds and **plays it in a real browser**, reviews the screenshots against your request, routes bugs
back to the agent responsible, and releases a playable build. There is no fixed engine or genre template: a
platformer request produces a platformer, a twin-stick shooter request produces a twin-stick shooter.
All of it runs in the background on durable workers. The control room shows every task, artifact, tool call and log
as it happens.

```
request ─▶ Spec ─▶ Architect ─▶ Game Designer ─┬▶ Art Director ─▶ Asset Generator ──────────┐
                                               └▶ Gameplay Engineer (writes + self-tests code) ┴▶ Assembly ─▶ QA ─▶ [approval] ─▶ Release
                                                          ▲                                                    │
                                                          └────────── fix loop (bugs + screenshots) ───────────┘
```

## Quick start

Requirements: Docker (with Compose). Docker Desktop on macOS works.

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY (required); GEMINI_API_KEY or OPENAI_API_KEY for art
make up                       # builds the sandbox image + api, 2 workers, web, postgres, s3
open http://localhost:3300    # dashboard          (API docs: http://localhost:8800/docs)
```

Host ports default to **3300** (web), **8800** (API), **55432** (Postgres) and **58333** (S3). They were chosen to
avoid ports already in use on the development machine. Change them via `WEB_HOST_PORT`, `API_HOST_PORT`,
`POSTGRES_HOST_PORT` and `S3_HOST_PORT`. If you change the API port, also set `PUBLIC_API_URL`,
`NEXT_PUBLIC_API_URL` and `CORS_ORIGINS`.

Then click **Create new game**, describe a game (or pick an example such as *Lantern Knight*), and submit. You land back on the
dashboard right away. Open the job to watch the DAG fill in live, click any agent to inspect it, browse the
artifacts, and play the game on the **Play** tab once Assembly finishes. A full run usually takes 10-25 minutes; writing and
self-testing the game code is the longest step. Run several jobs at once: workers share the queue.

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
| `LLM_PROVIDER` | `auto` | `anthropic` / `openai` (any OpenAI-compatible endpoint); `auto` picks whichever key is set. An LLM is required |
| `ANTHROPIC_API_KEY`, `LLM_MODEL` | –, `claude-opus-5-5` | Claude provider (official SDK; structured outputs and the server-side refusal fallback) |
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_LLM_MODEL` | – | OpenAI-compatible chat provider |
| `IMAGE_PROVIDER`, `IMAGE_MODEL`, `IMAGE_API_KEY`, `IMAGE_BASE_URL` | `auto`, `gpt-image-1` | Image generation: `openai` / `gemini` / `procedural`; `auto` picks OpenAI, then Gemini, then the procedural renderer |
| `GEMINI_API_KEY`, `GEMINI_IMAGE_MODEL`, `GEMINI_IMAGE_API` | –, `gemini-nano-banana-2.1`, `interactions` | Google Gemini (Nano Banana) image generation; use `generate_content` for legacy models |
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

**Agents.** Spec, Architect, Game Designer, Art Director, Asset Generator, Gameplay Engineer, Assembly, QA, Release.
Every design and code agent needs an LLM; there is no rule-based or template fallback (without a provider the
project fails at the spec step with a clear message).

**No fixed engine.** The Gameplay Engineer writes all of the game - scenes, entities, rules, every level, controls,
HUD, pause and end screens - in TypeScript on Phaser 3.90. It verifies its own code in the sandbox (strict `tsc`,
unit tests, production build and a short browser playtest with placeholder art) and repairs failures before
handing over. The only shared code is `@gameforge/kit` (`packages/kit`): boot/scaling, generated-asset loading,
buttons/labels, synthesised sound effects, persistence and the QA TestBridge. `packages/kit/CONTRACT.md` is the
contract each game follows so QA can play it; `packages/kit/example/` is a small reference game.

**Assets.** The designer decides which images the game needs (player, enemies, tiles, items, backgrounds, icons).
A pluggable image provider renders them: Google Gemini image generation, the OpenAI Images API, or procedural
placeholder art labelled `procedural`. Gemini can't output transparency, so sprites are generated on a flat
magenta backdrop that is keyed out locally (border-connected flood fill plus edge colour un-mixing). Processing
trims, fits each image to its designed size (aspect preserved), masks round assets and validates the result.

**QA.** Strict type-check, Vitest, and a genre-agnostic Playwright playtest in sandboxed Chromium that plays the
game with the controls it declares (every input must change the game state, 30 s of play, pause, level complete,
victory, game over, mobile layout, console errors). Then a **visual review**: Claude sees the screenshots next to
the original request and must confirm it is recognisably the requested game, checking each must-have. Mismatches
and bugs go back to the Gameplay Engineer (with the screenshots) or the Asset Generator.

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
| Google Gemini images (`GEMINI_API_KEY`) | Implemented (Interactions API with image output and aspect ratio; legacy `generateContent`; backdrop keying). Not exercised live. |
| Vercel (`VERCEL_TOKEN`) | Implemented (v13 deployments with inline files, readiness polling, reachability probe). Not exercised live. |
| S3 static hosting (`DEPLOY_S3_*`) | Implemented with a reachability check. Not exercised live. |

An LLM provider is required to generate games. Without an image key the art is procedural placeholder art,
labelled `procedural`, never `ai`.

## Automated tests (results from this build)

| Suite | Command | Result |
|---|---|---|
| Backend unit | `make test-unit` | **31 passed** (design validation, code policy checks, edit application, file ordering, asset processing and keying, Gemini/Anthropic providers incl. stream retries, routing, host-suspend detection, schemas) |
| Kit + example | `make test-kit` | strict `tsc` clean and `vite build` of the kit with its example game |
| Integration | `make test-integration` | **5 passed** (about 2-4 min) (exclusive claims, lease reclaim, reclaim-after-cancel, cancellation, and a full pipeline with a scripted LLM: sandbox self-test → build → QA catches an injected type error → Gameplay Engineer fix → playtest + visual review pass → release) |
| Web | `npm run lint`, `tsc` | clean |

Live runs (Claude Sonnet 5.5 + Gemini; costs are estimates from the price table in `tools/llm/base.py`):

* **Lantern Knight** (platformer): released, 18/18 checks, about $1.53. Reviewed under an earlier, weaker QA gate: the
  review listed the exit door as MISSING (it exists in the code but was off screen) and that did not block release.
  The released build also has leftover magenta in its windows. It has not been re-run under the current gate.
* **Garden Merge** (match-3): **not released**, about $2.18. All 12 must-haves were confirmed (8-9 on screen, the rest
  by reading the source), but QA rejected the build because the grid overlaps the board frame. The repair could not
  be verified: the sandbox build was killed for lack of memory (exit 137, Docker VM 5.8 GB shared with other stacks).

No game has yet been released end to end under the current QA gate.

## Known limitations

* 2D only (Phaser 3). Games are single-player and run in the browser.
* Generated games are as good as the model's code: the sandbox self-test, playtest and visual review catch
  crashes, broken flows, unresponsive controls and games that don't match the request, but not every balance or
  fun problem. A request can fail after `MAX_FIX_ITERATIONS` correction loops; there is no fallback game.
* QA reaches the end screens through each game's own `debugWin`/`debugLose` hooks (recorded in the report); it does
  not prove every level is beatable by a human.
* Reference images are stored as artifacts but not yet passed to the Art Director or image models.
* Workers need the Docker socket to start sandboxes, which is a privileged host capability. In production use a
  rootless or remote Docker daemon, gVisor, or Firecracker (for example, a sandbox service).
* Single tenant: there is no authentication or authorisation on the API/UI yet.
* Audio is synthesised SFX only (no music track).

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
packages/kit/       @gameforge/kit — thin Phaser helpers + QA bridge, CONTRACT.md, example game
packages/templates/ generic Vite game project the Assembly agent fills with generated code and art
qa/                 Playwright playtest driven by the QA agent inside the sandbox
sandbox/            Isolated build/test image (Node, Vite, TS, Vitest, Playwright/Chromium)
web/                Next.js + Tailwind + shadcn/ui + React Flow control room
infra/              S3 gateway configuration
docs/               architecture.md, api.md, events.md
```
