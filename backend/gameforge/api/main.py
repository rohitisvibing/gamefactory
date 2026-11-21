from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from gameforge.api.routes import misc, projects
from gameforge.config import get_settings

app = FastAPI(
    title="GameForge API",
    version="0.1.0",
    description="Autonomous agentic game software factory. Submit a game request; agents produce a tested, "
                "playable build. Live progress is available via Server-Sent Events at /api/events/stream.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Artifact-Version"],
)
app.include_router(projects.router)
app.include_router(misc.router)


@app.get("/api/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}
