# Shortcuts for common tasks. On Windows, run these from Git Bash or WSL,
# or copy the command after the colon into PowerShell.
.PHONY: retrain demo-reviews up down logs migrate test lint fmt data seed train mlflow test-ml demo demo-docker users score bench web test-web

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
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests scripts

fmt:       ## Auto-fix lint issues and format code
	cd backend && uv run ruff check --fix . && uv run ruff format .

data:      ## Phase 1: download Olist, simulate returns, score the rule baseline
	cd ml && uv run python -m returnguard_ml.data.download \
		&& uv run python -m returnguard_ml.data.simulate \
		&& uv run python -m returnguard_ml.evaluate_rules

seed:      ## Load data/processed into Postgres (needs `make up` or `docker compose up db`)
	cd backend && uv run alembic upgrade head && uv run python -m app.db.seed

demo-docker: ## Everything (data, model, DB, logins) inside Docker: no uv needed
	docker compose --profile setup run --rm setup && docker compose restart api

demo:      ## Phase 3: seed the DB, create demo logins, batch-score the test months
	$(MAKE) seed users score

users:     ## Phase 3: create the demo analyst and admin logins (local only)
	cd backend && uv run python -m app.jobs.create_user --demo

score:     ## Phase 3: score stored returns from 2018-06-01 and fill the review queue
	cd backend && uv run python -m app.jobs.score_returns

retrain:   ## Retrain with analyst verdicts; promote only if not worse (DRY=1 to compare only)
	cd backend && uv run python -m app.jobs.retrain $(if $(DRY),--dry-run,)

demo-reviews: ## Demo: decide 300 open review cases like a review team would
	cd backend && uv run python -m app.jobs.demo_reviews --cases 300

bench:     ## Phase 3: measure POST /score/return latency (needs the API running)
	cd backend && uv run python -m scripts.bench_score -n 300

train:     ## Phase 2: train and compare models, write docs/results/model_comparison.md
	cd ml && uv run python -m returnguard_ml.model.train

mlflow:    ## Browse training runs at http://127.0.0.1:5000
	cd ml && uv run mlflow ui --backend-store-uri sqlite:///../mlruns/mlflow.db

test-ml:   ## Lint, type check and test the ml/ project
	cd ml && uv run ruff check . && uv run ruff format --check . && uv run mypy src tests && uv run pytest --cov

web:       ## Phase 4: run the dashboard without Docker on http://localhost:5173 (needs the API on :8000)
	cd frontend && npm install && npm run dev

test-web:  ## Phase 4: lint, type check, test and build the dashboard
	cd frontend && npm ci && npm run lint && npm run typecheck && npm test && npm run build
