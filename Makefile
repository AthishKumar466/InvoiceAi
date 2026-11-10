.DEFAULT_GOAL := help
PY := backend/.venv/bin/python
SHELL := /bin/bash

help:  ## Show the available commands
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-14s %s\n", $$1, $$2}'

toolchain:  ## Install Node, Python 3.12 and Tesseract into .tools, without sudo
	./scripts/bootstrap_toolchain.sh

setup:  ## Prepare a fresh checkout
	./scripts/setup.sh

start:  ## Run the app at http://localhost:8000
	cd backend && .venv/bin/python -W ignore -m uvicorn app.main:app --port 8000

dev:  ## Run the API with reload. Run `npm run dev` in frontend/ alongside it.
	cd backend && .venv/bin/python -W ignore -m uvicorn app.main:app --port 8000 --reload

build:  ## Rebuild the frontend
	source scripts/env.sh && cd frontend && npm run build

data:  ## Regenerate the synthetic dataset, then validate it
	cd backend && .venv/bin/python -W ignore -m data_generation.generate_all
	cd backend && .venv/bin/python -W ignore -m data_generation.validate_dataset --deep

reset:  ## Rebuild the local database from the seed data
	cd backend && .venv/bin/python -W ignore -m data_generation.seed_database --reset

test:  ## Run the backend and frontend unit tests
	cd backend && .venv/bin/python -W ignore -m pytest tests -q
	source scripts/env.sh && cd frontend && npx vitest run

test-postgres:  ## Run the backend tests against real PostgreSQL
	./scripts/start_postgres_tests.sh

e2e:  ## Run the end-to-end browser tests
	source scripts/env.sh && cd frontend && npx playwright test

smoke:  ## One real Gemini call, using a key from .env
	cd backend && .venv/bin/python -W ignore scripts/gemini_smoke_test.py

.PHONY: help toolchain setup start dev build data reset test test-postgres e2e smoke
