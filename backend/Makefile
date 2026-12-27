# Short aliases for the schema CLI — the `npx prisma ...` equivalent.
# Every target just forwards to `python -m app.cli`.

# Interpreter resolution, in priority order:
#   1. a local .venv, if you use one
#   2. $CONDA_PREFIX — the ACTIVATED env, which is authoritative
#   3. plain `python` from PATH
#
# Step 2 exists because "python on PATH" and "the activated conda env" are not
# the same thing. On Anaconda installs that put base on the system PATH, the
# prompt can read (resume-ai) while `python` still resolves to base — and then
# every package installed into the env is invisible. The symptom is a
# ModuleNotFoundError for something `conda list` plainly shows as installed.
# $CONDA_PREFIX is set by `conda activate` itself, so it cannot disagree.
PY := $(shell \
	if [ -x .venv/bin/python ]; then echo .venv/bin/python; \
	elif [ -n "$$CONDA_PREFIX" ] && [ -x "$$CONDA_PREFIX/bin/python" ]; then echo "$$CONDA_PREFIX/bin/python"; \
	else echo python; fi)

# Windows: use .\make.ps1 <target> instead — same target names.

.PHONY: writer-report writer-report-llm help up down logs ps doctor which-python env env-file env-update db-push db-status db-seed db-reset \
        db-inspect db-sql db-create db-drop migrate migrate-deploy migrate-status \
        migrate-down test lint run worker scheduler jobs jobs-dedupe-dry jobs-dedupe test-live cov env-check models models-probe models-gen models-gen-all critic-report critic-report-llm ats-report ats-report-llm storage-status storage-verify storage-prune storage-prune-dry storage-prune-hard

help:
	@echo "Services (docker compose, run from the repo root)"
	@echo "  make up               start Postgres + MinIO + Redis, wait for the db"
	@echo "  make ps               service status"
	@echo "  make logs             follow logs"
	@echo "  make down             stop (volumes survive)"
	@echo ""
	@echo "Environment (environment.yaml = packages, .env = settings)"
	@echo "  make env-file         create backend/.env from .env.example"
	@echo "  make which-python     show which interpreter these targets use"
	@echo "  make doctor           diagnose a broken environment"
	@echo "  make env              conda env create -f environment.yaml"
	@echo "  make env-update       conda env update --prune"
	@echo ""
	@echo "  backend/.env is THIS directory's config and holds real secrets."
	@echo "  The browser app is configured separately in frontend/.env.local."
	@echo ""
	@echo "Schema (app/models.py is the source of truth)"
	@echo "  make db-push          create database + tables to match the models"
	@echo "  make db-push-seed     ... and seed"
	@echo "  make db-status        show drift between models and database"
	@echo "  make db-inspect       tables, columns, row counts"
	@echo "  make db-seed          run the seeder"
	@echo "  make db-reset         drop, recreate, push, seed (destructive)"
	@echo "  make db-sql           write schema.sql"
	@echo ""
	@echo "Migrations"
	@echo '  make migrate m="add x"  autogenerate a revision and apply it'
	@echo "  make migrate-deploy     apply pending revisions"
	@echo "  make migrate-status     current revision and history"
	@echo "  make migrate-down       roll back one revision"
	@echo ""
	@echo "  make test / make lint / make run"
	@echo ""
	@echo "Job search background processes (need JOB_SEARCH_ENABLED=true)"
	@echo "  make worker           run queued job searches"
	@echo "  make scheduler        new-job watcher: queues due sources every 2 min"
	@echo "  make jobs             worker + scheduler together (Ctrl+C stops both)"
	@echo "  make jobs-dedupe-dry  list duplicate search profiles per resume"
	@echo "  make jobs-dedupe      merge them (keeps every shortlist/dismiss)"
	@echo ""
	@echo "AI transport (needs UNOROUTER_API_KEY in backend/.env)"
	@echo "  make models              which models the key can actually call"
	@echo "  make cov                 coverage, hermetic (no API calls)"
	@echo "  make test-live           ALSO run tests that call real providers"
	@echo "  make env-check           every import is declared in environment.yaml"
	@echo "  make models-gen          time a REAL ~40-word generation per task"
	@echo "  make models-gen-all      time a real generation on EVERY free model"
	@echo "  make models-probe        probe EVERY model a provider advertises"
	@echo "                           (PROVIDER=nvidia|groq, takes a few minutes)"
	@echo "  make storage-status      classify everything under data/"
	@echo "  make storage-verify      report resumes whose uploaded file is missing"
	@echo "  make storage-prune-dry   show what would be deleted, delete nothing"
	@echo "  make storage-prune       delete fixtures + orphans (keeps live + exports)"
	@echo "  make storage-prune-hard  ... and exports too"
	@echo "  make ats-report          check the ATS gate offline (free)"
	@echo "  make ats-report-llm      score acronym expansions live (3 runs)"
	@echo "  make critic-report       score the rule critic offline"
	@echo "  make critic-report-llm   ... and the live LLM critic (paced; ~1 min)"

# `up` waits on db only: a bare --wait fails when the one-shot minio-init exits.
up:
	cd .. && docker compose up -d && docker compose up -d db --wait
	@cd .. && docker compose ps

ps:
	cd .. && docker compose ps

logs:
	cd .. && docker compose logs -f

down:
	cd .. && docker compose down

# Print the interpreter these targets will actually use. First thing to check
# when an import fails for a package `conda list` says is installed.
which-python:
	@$(PY) doctor.py --which

doctor:
	$(PY) doctor.py

# Never clobber an existing .env: it holds the only copy of the API key, and
# a task runner that silently overwrites secrets is a task runner nobody can
# trust. Re-running this is always safe.
env-file:
	@if [ -f .env ]; then \
		echo "backend/.env already exists — leaving it alone."; \
	else \
		cp .env.example .env; \
		echo "created backend/.env — add UNOROUTER_API_KEY (optional)."; \
	fi

env:
	conda env create -f environment.yaml

env-update:
	conda env update -f environment.yaml --prune

fetch-models:
	$(PY) -m app.fetch_models

db-push:
	$(PY) -m app.cli db push

db-push-seed:
	$(PY) -m app.cli db push --seed

db-create:
	$(PY) -m app.cli db create

db-drop:
	$(PY) -m app.cli db drop

db-status:
	$(PY) -m app.cli db status

db-inspect:
	$(PY) -m app.cli db inspect

db-seed:
	$(PY) -m app.cli db seed

db-reset:
	$(PY) -m app.cli db reset

db-sql:
	$(PY) -m app.cli db sql --out ../schema.sql

# usage: make migrate m="add users.linkedin_url"
migrate:
	@test -n "$(m)" || (echo 'usage: make migrate m="your message"'; exit 1)
	$(PY) -m app.cli migrate dev -m "$(m)"

migrate-deploy:
	$(PY) -m app.cli migrate deploy

migrate-status:
	$(PY) -m app.cli migrate status

migrate-down:
	$(PY) -m app.cli migrate down

test:
	$(PY) -m pytest -q

env-check:
	$(PY) scripts/check_env_declares_imports.py

test-live:
	$(PY) -m pytest -q --live

cov:
	$(PY) -m pytest -q --cov=app --cov=scripts --cov-report=term-missing

lint:
	$(PY) -m ruff check app tests

# Answers "which models can this key actually call?" -- listing a model is not
# the same as being entitled to it, so this makes one real call per model.
models:
	$(PY) -m scripts.check_model_access

# Catalogue listing != entitlement. `make models` only tests the ids we have
# configured; this probes EVERY chat model the provider advertises, so you can
# pick a replacement from what answered rather than from what looked plausible.
# PROVIDER defaults to nvidia: make models-probe PROVIDER=groq
models-probe:
	$(PY) -m scripts.check_model_access --probe $(or $(PROVIDER),nvidia)

# A 1-token ping measures queueing, not work. This times a ~40-word rewrite
# on each task model, which is what actually times out.
models-gen:
	$(PY) -m scripts.check_model_access --generate

# Pick a replacement writer on measured generation latency, not a ping.
models-gen-all:
	$(PY) -m scripts.check_model_access --generate-all $(or $(PROVIDER),nvidia)

critic-report:
	$(PY) -m scripts.critic_report

# --sleep keeps the run inside the provider's rate limit. It was 60s on
# UnoRouter (1 req/min/model); on NVIDIA/Groq 3s is ample, so the corpus goes
# from ~18 minutes to under a minute. Never drop it to 0: an unpaced run
# throttles, every case degrades to the rule engine, and the report once
# produced a confident and completely false quality verdict as a result.
storage-status:
	$(PY) -m app.cli storage status

storage-verify:
	$(PY) -m app.cli storage verify

storage-prune-dry:
	$(PY) -m app.cli storage prune

storage-prune:
	$(PY) -m app.cli storage prune --force

storage-prune-hard:
	$(PY) -m app.cli storage prune --force --exports

ats-report:
	$(PY) -m scripts.ats_report

ats-report-llm:
	$(PY) -m scripts.ats_report --llm --runs 3 --sleep 2

writer-report:
	$(PY) -m scripts.writer_report

writer-report-llm:
	$(PY) -m scripts.writer_report --llm --sleep 3

critic-report-llm:
	$(PY) -m scripts.critic_report --llm --sleep 3

run:
	$(PY) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Job search background processes (docs/jobs). Neither reloads on code
# changes: after editing app/, stop and start them again.
worker:
	$(PY) -m app.worker

scheduler:
	$(PY) -m app.scheduler

# Both in one terminal; log lines say app.worker / app.scheduler. The trap
# takes the whole process group down on Ctrl+C so neither is left orphaned.
jobs:
	@trap 'kill 0' INT TERM; \
	$(PY) -m app.scheduler & \
	$(PY) -m app.worker & \
	wait

# One search profile per resume (a derive race once left 7 on one resume).
# Dry run lists them; jobs-dedupe merges, keeping every shortlist/dismiss.
jobs-dedupe-dry:
	$(PY) -m app.cli jobs dedupe-profiles

jobs-dedupe:
	$(PY) -m app.cli jobs dedupe-profiles --force
