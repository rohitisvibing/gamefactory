---
title: "GameForge: I built a game studio where the employees are AI agents"
subtitle: "Type a sentence, get a playable, tested browser game, and watch eleven agents build it live."
date: 2026-11-24
tags: [AI agents, orchestration, Python, FastAPI, Next.js, Phaser, Playwright, Docker]
repo: https://github.com/rohitisvibing/gamefactory
cover: screenshots/05b-pipeline-dag-closeup.png
---

# GameForge: I built a game studio where the employees are AI agents

![The production pipeline for one game: eleven agents, a failed build, a fix loop, and a release](screenshots/05b-pipeline-dag-closeup.png)

Most "AI makes games" demos stop at a chat window that pastes code back to you. You still copy it somewhere, run it,
find out it's broken, and paste the error back in. The AI wrote code, but you are still the build system, the QA team
and the project manager.

I wanted to see what it takes to remove the human from that loop. So I built **GameForge**: a small, autonomous game
studio where every job is done by a specialised agent. You submit a one-line idea:

> *"Build me a colorful underwater Bubble Shooter game with progressive difficulty, animated bubbles, power-ups, and
> 20 levels."*

About a minute later, you have a playable browser game. It has been type-checked, unit-tested, **played by a bot in a
real browser**, fixed where it broke, and released, with every decision recorded along the way.

**Code:** [github.com/rohitisvibing/gamefactory](https://github.com/rohitisvibing/gamefactory)

---

## What it looks like

### The factory floor

![Factory dashboard](screenshots/01-dashboard-factory-floor.png)

The dashboard is the studio at a glance: projects, active jobs, completions, average request-to-release time, and how
busy each agent is. Every number comes from persisted production state; nothing on screen is simulated. The pills in
the header are just as honest. In these screenshots there are no LLM or image API keys configured, so the header
literally says **"LLM: rule-based"** and **"images: procedural"**.

### Asking for a game

![New game request form](screenshots/02-new-game-request.png)

A request is a title, a description and a few optional knobs: genre, theme, difficulty, platform, level count, a cost
budget, how many QA fix loops to allow, and whether a human must approve the release. There is also a **QA
self-test** option that deliberately injects a defect, so you can watch the system catch and repair its own bugs.
Hitting *Start production* creates a durable job and drops you straight back on the dashboard. Close the tab if you
like; the work carries on in the background.

### The control room

![Live control room during a fix loop](screenshots/04-control-room-live-fix-loop.png)

This is the screen I'm proudest of. Each node is a real task in the production DAG, coloured by its persisted state.
Edges are labelled with the **artifacts** handed from one agent to the next (`game-spec.json`, `hooks.ts`,
`levels.json` and so on). The feed on the right is the raw event stream. Running nodes pulse, and their latest log line
updates live over Server-Sent Events.

In the screenshot above, *Pine Hollow* is mid-way through a **fix loop**. Its first build failed type-checking, so the
orchestrator sent the bug to the Mechanics agent, rebuilt the game, and is now re-testing it in a browser.

![The same pipeline after release](screenshots/05-control-room-completed-fix-loop.png)

---

## The eleven employees

| Agent | Job | Hands off |
|---|---|---|
| Product / Spec | Turns the request into a structured spec, lists its assumptions | `game-spec.json`, `feature-list.json`, `acceptance-criteria.json` |
| Game Architect | Picks a template and reusable components, writes the production plan | `architecture.md`, `production-plan.json` |
| Game Designer | Rules, scoring, combos, power-ups, difficulty curve | `game-design.md` |
| Art Director | Palette, font, motifs, one image prompt per asset | `art-direction.json`, `asset-prompts.json` |
| Level Designer | Level progression: patterns, colours, pressure | `level-design.json` |
| Mechanics Engineer | Gameplay config plus a **TypeScript hooks module** | `mechanics-config.json`, `hooks.ts` |
| Asset Generator | Generates, masks, validates and packs sprites | `assets/*`, sprite sheet, manifest |
| Level Generator | Builds concrete hex-grid levels and validates them | `levels.json`, validation report |
| Assembly | Template + runtime + generated modules → type-check → Vite build | `source.zip`, `build.zip`, git commit |
| QA & Playtest | Static analysis, unit tests, **browser playtest** | `test-report.json`, `bug-report.json`, screenshots |
| Release | Checks the QA verdict, packages, deploys | release bundle, preview URL |

The architect's plan is not just a document: the orchestrator **expands it into tasks**. Design work fans out in
parallel (designer, art director and level designer at once), production work fans out again, and everything joins
at Assembly.

---

## The part nobody demos: the harness

The hardest lesson of the project was that **an agent is mostly not the prompt**. It's everything around the prompt.
So every agent runs inside the same harness, which provides:

- **Context, by reference.** Agents don't chat with each other. They read artifacts by name. The harness resolves
  each name to a specific artifact ID and version, and records it, so you can always see exactly which version of the
  spec a given build used.
- **A tool registry with permissions.** The Level Generator can't deploy. QA can't call the LLM. Every tool call is
  logged with its arguments, result and duration, and secrets are redacted.
- **Budgets and timeouts.** Token, dollar, call-count and image limits are checked *before* every LLM or image call.
- **Structured outputs.** LLM responses are constrained to a JSON schema, validated with Pydantic, and re-prompted
  with the validation errors if they fail.
- **Provenance.** Every artifact is labelled `ai`, `procedural`, `deterministic`, `computed`, `build` or `user`.

![Inspector: the build failed type-check and the bug was routed to the Mechanics agent](screenshots/06-inspector-build-failed-bug-routed.png)

Clicking any node opens the **execution inspector**. Here the first Assembly attempt reported `build_failed`. The
TypeScript error points at `src/generated/hooks.ts`, so the orchestrator routed a blocker bug to the **Mechanics**
agent rather than to Assembly. Ownership routing turned out to matter a lot: a bug sent to the wrong agent is a wasted
iteration.

![Inspector: tool calls, with the sandboxed browser playtest expanded](screenshots/07-inspector-tool-calls.png)

![Inspector: the agent's log](screenshots/08-inspector-logs.png)

---

## Durable orchestration without Temporal

I wanted jobs to survive anything: closing the browser, restarting the API, or a worker dying mid-task. The usual
answer is Temporal. I chose a smaller one: **Postgres is the queue.**

- Workers claim work with `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1)`, so two workers can never
  grab the same task.
- A claimed task holds a **lease** that a heartbeat thread keeps extending. If a worker dies, its lease expires and
  any other worker puts the task back on the queue.
- Every state change is written to an `events` table *and* broadcast with Postgres `NOTIFY`. The UI's live stream is
  that table, so a reconnecting browser simply resumes from the last sequence number it saw.

To test it, I killed a Docker container while it was in the middle of a QA playtest. About 90 seconds later another
worker picked the task up as *attempt 2*, the retry history recorded `lease expired (worker … presumed dead)`, and the
game shipped anyway. That one test gave me more confidence than any amount of reading would have.

**Fix loops** are a feature of the orchestrator, not of any one agent. Any agent can report `needs_fix` along with
bugs tagged by owner. The orchestrator then:

1. creates fix tasks for those owners;
2. queues a new Assembly and QA;
3. marks stale downstream tasks as superseded;
4. re-points Release at the new QA task.

It's capped (three loops by default), and if the cap runs out, the project fails honestly instead of shipping.

---

## Agents write data and typed modules, not free-form code

Letting a model rewrite a game engine from scratch every time is a good way to ship nothing. Instead I built a reusable
**Phaser 3 runtime**: scene flow, responsive scaling, synthesised WebAudio sound effects, scoring, lives, save state,
pause, menus, plus a complete Bubble Pop plugin. The agents produce **data** (`game.json`, `levels.json`) and one
**typed extension module**:

![The generated hooks module, typed against the runtime's extension API](screenshots/10-artifact-generated-hooks.png)

`hooks.ts` implements a small `BubblePopHooks` interface: scoring modifiers, next-colour picking, level-start banners
and clear bonuses. That gives the model a narrow, typed surface where creativity is cheap and mistakes are caught by
`tsc` in seconds. The runtime also sanitises hook return values and isolates hook exceptions, so a bad hook can make a
game worse but cannot crash it.

![Artifact explorer gallery](screenshots/09-artifacts-gallery.png)

Everything an agent produces lands in the **artifact explorer**: specs, design docs, sprites, the sprite sheet,
levels, source, builds, test reports and QA screenshots. Every artifact has version history, provenance and a
validation status.

![Generated levels](screenshots/12-artifact-levels.png)

---

## QA that actually plays the game

The rule I set for myself: **QA must never pass a game just because it compiles.**

Every build goes into a throwaway Docker container with **no network**, CPU and memory caps, all Linux capabilities
dropped, and a non-root user. Generated code never runs inside the API. Inside the container QA runs:

1. `tsc --noEmit`;
2. Vitest: the runtime's own tests, a validation test for every generated level, and contract tests for the hooks;
3. a **Playwright playtest** of the production build in headless Chromium.

The playtest drives the game through *real* pointer and keyboard input. A small shot-planning bot aims and fires, and
the checks cover:

- level 1 cleared by playing, plus a sample of later levels;
- pops raise the score;
- the game advances to the next level;
- pause and resume work;
- every level loads with no floating bubbles;
- losing on purpose shows the game-over screen;
- the victory screen appears;
- no console errors.

![Test report artifact](screenshots/11-artifact-test-report.png)

These are the screenshots QA itself took while playing *Coral Cascade*:

![QA bot: menu](screenshots/15-game-menu.png)
![QA bot: mid-play](screenshots/17-game-midplay.png)
![QA bot: level clear](screenshots/18-game-level-complete.png)
![QA bot: paused](screenshots/19-game-paused.png)

![QA bot: level 12](screenshots/23-game-level-12.png)
![QA bot: level 20 with stones and a lightning power-up](screenshots/24-game-level-20.png)
![QA bot: game over](screenshots/20-game-over.png)
![QA bot: victory](screenshots/21-game-victory.png)

To prove the loop works, I built two self-test defects into the product:

- **`hooks_type_error`** ships a broken `hooks.ts`. Assembly's type-check catches it, the bug goes to Mechanics, the
  game is rebuilt and released.
- **`level_floating`** ships a level with a bubble island that isn't attached to anything. *Both* the level unit test
  and the browser's all-levels check flag it, the bug goes to the Level Generator, and the level is regenerated.

### Then it caught a bug I hadn't planted

While I was taking the screenshots for this post, I ran three games at once on my laptop. One of them, *Coral
Cascade*, had no injected defect, yet it still went through a fix loop. The reason: three headless Chromiums were
fighting over a 2-CPU sandbox budget, a `page.screenshot` call timed out, and QA reported a blocking bug. The fix loop
rebuilt the game, re-ran QA, and it passed 18/18.

The system recovered, but it also **filed an infrastructure flake as a product bug and routed it to Assembly**. That
is a useful kind of failure to find. Classifying flakes separately from defects, and retrying them without counting a
fix iteration, is now first on my list.

---

## Playing it

![Game preview with QA status and deployments](screenshots/13-game-preview.png)

The **Play** tab embeds the released build with restart and fullscreen controls, the build version, the full QA
checklist and the deployment records. It is honest about deployment as well. Without hosting credentials, the release
is a *local preview served by the GameForge API*, and it is labelled **"not a public deployment"**. Vercel and S3
adapters exist, but they only mark a deploy as public after the URL has been checked and is actually reachable.

![Mobile viewport check](screenshots/22-game-mobile.png)

---

## Configuring the workforce

![Agents and harness configuration](screenshots/14-agents-and-harness-settings.png)

Providers are configured through environment variables only: the API reports *whether* a secret is set, never its
value. From the UI you can change:

- the model each agent uses, or force an agent onto its rule-based strategy;
- the tool-permission matrix;
- retry policies;
- execution budgets;
- worker concurrency, which applies live.

---

## Stack

- **Backend:** Python 3.13, FastAPI, SQLAlchemy and Alembic on PostgreSQL, Pydantic, the official Anthropic SDK plus
  an OpenAI-compatible adapter, Pillow, and the Docker SDK.
- **Orchestration:** a Postgres queue with `SKIP LOCKED`, leases and heartbeats, and `LISTEN/NOTIFY` feeding SSE.
- **Game:** Phaser 3, TypeScript, Vite, Vitest.
- **QA:** Playwright with Chromium in an isolated sandbox image.
- **Frontend:** Next.js 16, React 19, Tailwind 4, shadcn/ui, React Flow.
- **Infra:** Docker Compose with Postgres, S3-compatible storage (SeaweedFS), the API, two workers and the web app.

### By the numbers

| | |
|---|---|
| Request → released game (single job) | **~70 seconds** |
| Projects run while building and testing it | **23** (11 shipped) |
| Artifacts produced | **1,053** |
| QA checks per build | **18** (16 playtest + type-check + unit tests) |
| Automated tests | **64** backend unit, **21** runtime unit, **5** integration (including a full pipeline with a fix loop) |

---

## What I'd do next

- **Run it with real models.** Every LLM and image integration is implemented, but the runs in this post used the
  rule-based and procedural fallbacks because I had no API keys configured. Next is wiring in Claude and an image model,
  then measuring whether the designs and hooks they produce are actually better, with evals rather than vibes.
- **Treat flaky infrastructure as flaky.** Separate a flake from a defect, retry flakes cheaply, and only spend fix
  iterations on real bugs.
- **More genres.** Brick Breaker and Match Three plug into the same runtime interface; only Bubble Pop is complete
  today.
- **Visual QA.** Send QA's screenshots to a vision model to catch things a bot can't measure, such as art that clashes
  or text that's unreadable.
- **A solver instead of a bot.** Prove that every level can be won within its shot limit, instead of sampling a few.

The biggest takeaway: once agents exchange **artifacts** instead of chat messages, and an **orchestrator** owns what
happens next, a pile of prompts starts behaving like a production line. You can retry it, audit it, kill parts of it
and watch it recover.

**Source:** [github.com/rohitisvibing/gamefactory](https://github.com/rohitisvibing/gamefactory)
