# Shortcuts for common tasks. On Windows, run these from Git Bash or WSL,
# or copy the command after the colon into PowerShell.
.PHONY: up down logs migrate test lint fmt

up:        ## Start the whole stack (db, redis, migrations, api)
	docker compose up --build -d

down:      ## Stop everything (data is kept in the pgdata volume)
	docker compose down

logs:      ## Follow API logs
	docker compose logs -f api

migrate:   ## Create a new migration from model changes: make migrate m="add orders"
	cd backend && uv run alembic revision --autogenerate -m "$(m)"

test:      ## Run backend tests (needs `make up` for integration tests)
	cd backend && uv run pytest --cov

lint:      ## Lint, format check and type check
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests

fmt:       ## Auto-fix lint issues and format code
	cd backend && uv run ruff check --fix . && uv run ruff format .
