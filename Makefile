.PHONY: help up down logs sandbox-image infra migrate api worker web test test-unit test-runtime test-integration lint

help:
	@echo "make up               - build and start the full stack (postgres, s3, api, 2 workers, web)"
	@echo "make down             - stop the stack"
	@echo "make infra            - start only postgres + s3 (for local development)"
	@echo "make sandbox-image    - build the isolated build/QA sandbox image"
	@echo "make api|worker|web   - run a component locally against 'make infra'"
	@echo "make test             - backend unit tests + runtime/template unit tests"
	@echo "make test-integration - queue, lease recovery and full pipeline tests (needs infra + sandbox image)"

up: sandbox-image
	cp -n .env.example .env 2>/dev/null || true
	docker compose up -d --build
	@echo "Dashboard: http://localhost:$${WEB_HOST_PORT:-3300}   API: http://localhost:$${API_HOST_PORT:-8800}/docs"

down:
	docker compose down

logs:
	docker compose logs -f api worker

sandbox-image:
	docker compose --profile build build sandbox

infra:
	cp -n .env.example .env 2>/dev/null || true
	docker compose up -d postgres s3

migrate:
	cd backend && uv run alembic upgrade head

api: migrate
	cd backend && uv run uvicorn gameforge.api.main:app --port 8800 --reload

worker:
	cd backend && uv run python -m gameforge.worker

web:
	cd web && npm install && npm run dev -- -p 3300

test: test-unit test-runtime

test-unit:
	cd backend && uv run pytest -q tests/unit

test-runtime:
	cd sandbox && npm install --no-audit --no-fund
	cd packages/runtime && ln -sfn ../../sandbox/node_modules node_modules && ./node_modules/.bin/tsc -p . && ./node_modules/.bin/vitest run

test-integration:
	cd backend && GAMEFORGE_INTEGRATION=1 uv run pytest -q tests/integration

lint:
	cd web && npm run lint
