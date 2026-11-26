# GameForge API + worker image (build context: repository root)
FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv

WORKDIR /app/backend
ENV UV_HTTP_TIMEOUT=300 UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN uv sync --frozen --no-dev

# Runtime library, game templates and QA playtest suite used by the agents.
COPY packages/runtime/src /app/packages/runtime/src
COPY packages/runtime/tests /app/packages/runtime/tests
COPY packages/templates /app/packages/templates
COPY qa /app/qa

EXPOSE 8000
CMD ["uvicorn", "gameforge.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
