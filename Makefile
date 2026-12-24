# Validation targets are the factory gate (factory/factory.config.json). On Windows run from Git Bash.
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
PORT ?= 5110
AUDIT ?= 1
API := cd apps/api &&
WEB := cd apps/web &&

.PHONY: setup lint typecheck test test-e2e build dev-api dev-web dev-worker migrate seed bench

setup:
	$(API) uv sync --locked
	$(WEB) pnpm install --frozen-lockfile

lint:
	$(API) uv run ruff check . && uv run ruff format --check .
	$(WEB) pnpm lint
ifeq ($(AUDIT),1)
# CVE-2026-137940: Pillow ImageMath, which app/ never uses; drop the ignore once a fixed Pillow is out.
	$(API) uv run pip-audit --skip-editable --ignore-vuln CVE-2026-137940
	$(WEB) pnpm audit --audit-level high
endif

typecheck:
	$(API) uv run mypy .
	$(WEB) pnpm tsc --noEmit

test:
	$(API) uv run pytest -q --cov=app --cov-fail-under=70
	$(WEB) pnpm vitest run

test-e2e:
	$(WEB) pnpm exec playwright install --with-deps chromium && pnpm build && pnpm playwright test

build:
	docker build -f infra/docker/api.Dockerfile -t automarketer-api .
	$(WEB) pnpm build

dev-api:
	$(API) uv run uvicorn app.main:app --reload --port $(PORT)

dev-web:
	$(WEB) pnpm dev --port $(PORT)

dev-worker:
	$(API) uv run python -m app.worker

migrate:
	$(API) uv run alembic upgrade head

seed:
	$(API) uv run python -m app.seed

bench:
	@echo "make $@: not implemented yet (see docs/PRODUCT.md backlog)" >&2; exit 1
