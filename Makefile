SHELL := /bin/bash
PY := backend/.venv/bin/python
export RELAY_MODE := local

.PHONY: init build up down test check contract e2e
init:
	cd backend && uv sync --frozen --python 3.12
	cd frontend && npm ci --no-audit --no-fund
	$(MAKE) build
	$(PY) backend/manage.py migrate --noinput

build:
	cd frontend && npm run typecheck && npm run build

up:
	bash scripts/local.sh up

down:
	bash scripts/local.sh down

test:
	cd backend && RELAY_MODE=test .venv/bin/pytest -q tests

contract:
	set -o pipefail; RELAY_MODE=test $(PY) backend/manage.py contract | frontend/node_modules/.bin/openapi-typescript -o frontend/src/contract.d.ts

check: test build
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	$(PY) backend/manage.py makemigrations --check --dry-run
	set -o pipefail; RELAY_MODE=test $(PY) backend/manage.py contract | frontend/node_modules/.bin/openapi-typescript | diff - frontend/src/contract.d.ts
	if [[ -e .git ]]; then git diff --check; fi

e2e: build
	cd frontend && npm run test:e2e
