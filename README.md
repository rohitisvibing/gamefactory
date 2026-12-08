# GameForge

Describe a 2D game in a sentence or two. Nine AI agents design it, draw it, write its code, play it in a real
browser, and check the result against what you asked for. If it isn't the game you described, it doesn't ship.

![GameForge making a game: nine agents drawn as robots, with the Art director and Engineer working in parallel, beside the live log](blog/screenshots/app/02-workflow-live.webp)

There is no game template underneath. Ask for a platformer and the agents write a platformer; ask for a match-3 and
they write a match-3. Every game gets its own source code, its own art and its own QA run.

## What you get

- **A playable game** in your browser, with a menu, levels, pause, game over and victory screens, and touch controls.
- **The whole making of it**, live: which agent is working, what it is doing, every file it writes and every tool it calls.
- **Proof it matches your request.** Each requirement you wrote is checked against screenshots and the source code.
- **Everything it produced**, versioned and downloadable: the design, the art, the TypeScript source and the build.

| Home | What QA checked |
|---|---|
| ![The home page: a prompt to describe a game, above covers of the games already made](blog/screenshots/app/01-home.webp) | ![Garden Merge's requirements, each ticked, some confirmed in the code rather than on screen](blog/screenshots/app/06-requirements.webp) |

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) with Compose, an [Anthropic API key](https://console.anthropic.com/),
and ideally a [Gemini API key](https://aistudio.google.com/apikey) for the art. Give Docker at least 8 GB of memory:
games are built and tested in containers, and in testing builds were killed for lack of memory at 6 GB.

```bash
git clone https://github.com/rohitisvibing/gamefactory.git
cd gamefactory
cp .env.example .env          # then set ANTHROPIC_API_KEY, and GEMINI_API_KEY for AI art
make up                       # builds and starts everything; the first run takes several minutes
```

Open **http://localhost:3300**, describe a game, and press **Make game**. You'll go straight to its workflow and can
watch it being made. When it's done, play it on the **Play** tab.

To stop it, run `make down`. Your games are kept in Docker volumes; `docker compose down -v` deletes them.

### What a game costs and how long it takes

Each game makes a few dozen AI calls and draws around ten images. With the default model, Claude Sonnet 5.5, and
Gemini art, a game has cost **about $1.50 to $2.50** and takes **10 to 30 minutes**, longer when QA sends it back for
repairs. Every game is capped at **$5**: if it reaches that, it stops rather than spending more. Change the cap per
game under **Options**, or for all games in **Settings**. Costs are estimates from the price table in
`backend/gameforge/tools/llm/base.py`; your provider's billing is the final word.

Without an image key, the art is simple placeholder shapes, clearly labelled as not AI-made.

## How it works

```
your description
  → Spec → Architect → Designer ─┬→ Art director → Artist ─┐
                                 └→ Engineer ──────────────┴→ Assembly → QA → Release → playable game
                                       ↑                                    │
                                       └──── bugs and screenshots ──────────┘
```

| Agent | Does |
|---|---|
| Spec | Turns your description into a spec, including a list of concrete must-haves |
| Architect | Plans the scenes and modules for this game |
| Designer | Rules, characters, controls, every level, screens, and the list of images needed |
| Art director, Artist | A visual style, then every image, generated, cut out, sized and checked |
| Engineer | Writes the game's entire TypeScript source on Phaser 3, then builds and plays it in a sandbox and fixes what breaks |
| Assembly | Combines code and art into a production build |
| QA | Plays the build with its own controls, then has Claude compare screenshots and source with your request |
| Release | Packages the build that passed |

When QA rejects a build, each bug goes back to the agent responsible, and the game is rebuilt and tested again, up to
three times. If it still fails, the game fails; nothing else is shipped in its place.

Some details worth knowing:

- **Generated code never runs on your machine directly.** Builds and playtests run in throwaway containers with no
  network access, capped CPU and memory, and no Linux capabilities.
- **Jobs survive restarts.** Postgres is the work queue. If a worker dies mid-task, another picks the task up.
- **Agents don't chat.** They pass versioned files to each other, so you can see exactly which version of the design a
  build used.
- **Every game follows a small contract** (`packages/kit/CONTRACT.md`) that lets one QA bot play games it has never seen.

[docs/architecture.md](docs/architecture.md) has the full design, [docs/api.md](docs/api.md) the REST API, and
[docs/events.md](docs/events.md) the live event stream.

## Configuration

Settings live in `.env`. See [`.env.example`](.env.example) for the full list. The ones you're most likely to change:

| Setting | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | **Required.** Or use `OPENAI_API_KEY` with any OpenAI-compatible model |
| `LLM_MODEL` | `claude-sonnet-5-5` | The model the agents use |
| `GEMINI_API_KEY` | none | AI art with Gemini. `OPENAI_API_KEY` or `IMAGE_API_KEY` uses OpenAI Images instead |
| `MAX_FIX_ITERATIONS` | `3` | Repair rounds before a game fails |
| `WORKER_REPLICAS`, `WORKER_CONCURRENCY` | `2`, `4` | How many games and steps run at once |
| `DEPLOY_PROVIDER` | `local` | `local` serves games from your machine only. `vercel` or `s3` publish them, with `VERCEL_TOKEN` or `DEPLOY_S3_*` |
| `WEB_HOST_PORT`, `API_HOST_PORT` | `3300`, `8800` | If you change the API port, also update `PUBLIC_API_URL`, `NEXT_PUBLIC_API_URL` and `CORS_ORIGINS` |

Restart after changing `.env`: `docker compose up -d`. Keys are read from the environment only. The app reports
whether a key is set, never its value.

## Development

Run the parts locally instead of in containers:

```bash
make infra sandbox-image      # Postgres and storage in Docker, plus the build sandbox
make api                      # terminal 1
make worker                   # terminal 2, run as many as you like
make web                      # terminal 3, http://localhost:3300
```

Tests:

```bash
make test                     # backend unit tests, plus type-checking and building the example game
make test-integration         # the queue, crash recovery, and a full game made with a scripted stand-in for the
                              # model, including a planted bug that QA must catch. Needs `make infra sandbox-image`
                              # and no other workers running. Costs nothing.
make lint                     # web app
```

```
backend/              API, orchestrator, workers, agents, AI and image providers, sandbox, tests
packages/kit/         the thin layer every game is built on, its contract, and an example game
packages/templates/   the empty game project Assembly fills with generated code and art
qa/                   the browser playtest QA runs inside the sandbox
sandbox/              the isolated build and test image
web/                  the web app (Next.js)
docs/                 architecture, API and events
```

## Status and limitations

GameForge is a working prototype. It has made a platformer and a match-3 from plain descriptions with Claude and
Gemini. *Garden Merge*, the match-3, passed every check and the requirement review, though an operator restarted its
run along the way. A brand-new request may still need several repair rounds, or fail.

- **2D, single-player, browser games only.**
- **QA proves the game works, not that it's fun.** It reaches win and lose screens through test hooks each game
  provides, so it doesn't prove every level can be beaten.
- **Reference images** you attach are stored but not yet used by the art agents.
- **Workers use the Docker socket** to start sandboxes. That's fine on your own machine; for a shared server, use a
  rootless or remote Docker daemon, or a sandbox service.
- **No accounts or sign-in.** Run it locally or behind your own access control.
- **Sound is simple synthesised effects.** No music.

## License

No license has been granted. The code is public to read, but all rights are reserved: you may not copy, modify or
distribute it without permission.
