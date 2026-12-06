# Phase 0 learning guide: foundations

This guide explains every file added in Phase 0: what it does, why a production
team would do it this way, and how to talk about it in an interview. Read it
with the code open next to it.

---

## 1. The big picture

```
            your laptop                               GitHub
  ┌──────────────────────────────┐         ┌───────────────────────┐
  │ docker compose up            │  push   │ GitHub Actions (CI)   │
  │  ├─ db       (Postgres 16)   │ ──────► │  ├─ lint + mypy       │
  │  ├─ redis    (Redis 7)       │         │  ├─ tests (+ real DB) │
  │  ├─ migrate  (Alembic, once) │         │  └─ docker build      │
  │  └─ api      (FastAPI)       │         └───────────────────────┘
  └──────────────────────────────┘
```

Phase 0 builds no fraud logic. It builds the **road** every later phase drives
on: one command to run the system, one command to test it, and a robot (CI)
that checks every change. Teams set this up first because adding it later is
painful and every feature built before it is untested.

---

## 2. Monorepo

**What:** one Git repository holding `backend/`, `frontend/`, `ml/`, `data/`.

**Why:** the API, the model and the dashboard change together (a new feature
often touches all three). One repo means one pull request, one CI run, and one
link on your resume. Google and Meta famously use monorepos.

**Trade-off to mention:** monorepos need CI that only runs what changed once
they grow large. Ours is small, so we run everything.

---

## 3. Python tooling: `uv` and `pyproject.toml`

- **`pyproject.toml`** is the one config file for the Python project:
  dependencies *and* tool settings (Ruff, mypy, pytest).
- **`uv`** installs packages, creates the virtual environment (`.venv`) and
  writes **`uv.lock`**. It replaces `pip`, `venv` and `pip-tools`, and is 10 to
  100 times faster.
- **`uv.lock`** pins the exact version of every package (including
  dependencies of dependencies). Your laptop, CI and the Docker image install
  byte-identical environments, so "works on my machine" bugs disappear.
- **Dependency groups:** `pytest`, `ruff`, `mypy` are in the `dev` group. They
  are installed for development and CI, but **not** in the production image.

Commands you will use daily:

```bash
cd backend
uv sync              # install everything from uv.lock
uv add fastapi       # add a dependency (updates pyproject.toml and uv.lock)
uv add --dev pytest  # add a dev-only dependency
uv run pytest        # run a command inside the virtual environment
```

---

## 4. The FastAPI app (`backend/app/`)

```
app/
  main.py               create_app(): builds the FastAPI app, adds CORS, mounts routes
  core/config.py        Settings: every env var in one typed class
  core/logging.py       JSON log formatter
  db/base.py            SQLAlchemy Base + naming convention + timestamps mixin
  db/session.py         engine (connection pool) + get_db() per-request session
  models/customer.py    the first table
  api/v1/router.py      collects all v1 routes
  api/v1/routes/health.py  /health and /health/ready
```

Key ideas:

1. **Config from the environment (12-factor app).** `Settings` reads
   `DATABASE_URL`, `REDIS_URL` etc. The same Docker image runs locally, in CI and
   on Render with different env vars. No passwords are ever in the code.
   Pydantic validates types: a typo like `ENVIRONMENT=prod` fails at startup
   instead of at 2 a.m.

2. **App factory (`create_app`).** Building the app inside a function lets
   tests create a fresh app. You will see this pattern in Flask and FastAPI
   codebases at most companies.

3. **Versioned URLs (`/api/v1`).** When a breaking change comes, you add `/api/v2`
   and old clients keep working.

4. **Dependency injection (`Depends(get_db)`).** FastAPI opens a database
   session for each request and **always** closes it, even on errors. Tests can
   swap the dependency for a fake.

5. **Liveness vs. readiness.** This is a classic interview topic.
   - `/health` (liveness): "is the process alive?" It must not touch the
     database, or a slow database would make the platform restart a healthy API.
   - `/health/ready` (readiness): "can it serve traffic?" It checks Postgres and
     Redis and returns **503** if either is down, so the load balancer stops
     sending traffic until they recover.

6. **Structured JSON logs.** Production logs are searched by field
   (`level=ERROR`), which plain text does not allow. Phase 3 adds a request id
   to each line so you can follow one request through the system.

---

## 5. Database: SQLAlchemy 2.0 + Alembic

- **SQLAlchemy** maps Python classes to tables. `Mapped[str]` +
  `mapped_column(...)` is the modern 2.0 style with full type hints (mypy can
  check your queries).
- **Alembic** manages **migrations**: versioned scripts that change the
  database schema step by step. You never run `CREATE TABLE` by hand.

The workflow (memorise this, it comes up in interviews):

```bash
# 1. change or add a model in app/models/
# 2. generate a migration by diffing models vs. the database
uv run alembic revision --autogenerate -m "add orders table"
# 3. READ the generated file in alembic/versions/ (autogenerate is not perfect)
# 4. apply it
uv run alembic upgrade head
# 5. undo it if needed
uv run alembic downgrade -1
```

Details worth explaining:

- **Naming convention** (`db/base.py`): gives every index and constraint a
  predictable name (`ix_customers_email`), so later migrations can drop or alter
  them reliably.
- **`TimestampMixin`**: `created_at`/`updated_at` filled in by Postgres itself
  (`server_default=now()`), so every row has an audit trail.
- **`pool_pre_ping=True`**: Neon (serverless Postgres) closes idle connections;
  this checks a connection before using it.
- **Migration drift test** (`tests/test_migrations.py`): runs `alembic check`,
  which fails if someone changed a model but forgot the migration. CI also
  runs `downgrade base` then `upgrade head` to prove migrations are reversible.

---

## 6. Docker and Docker Compose

**`backend/Dockerfile`** uses a **multi-stage build**:

1. *builder* stage installs dependencies with `uv` from `uv.lock`.
2. *runtime* stage copies only the virtual environment and code into a fresh
   `python:3.12-slim` image. No compilers, no `uv`, no dev tools: smaller and
   with less attack surface.

Other production habits in that file:

- **Layer caching:** `pyproject.toml` and `uv.lock` are copied and installed
  *before* the app code, so editing code does not reinstall every package.
- **Non-root user (`appuser`):** if someone exploits the app, they are not root
  inside the container.
- **`HEALTHCHECK`:** Docker itself knows whether the API is healthy.

**`docker-compose.yml`** starts four services in order:

```
db, redis ──(healthy)──► migrate (runs alembic upgrade head, exits 0) ──► api
```

- `depends_on` + `condition: service_healthy` waits for Postgres to accept
  connections, not merely for the container to start (a common bug).
- Migrations run as a **separate one-off service**, not inside the API's start
  command. In production you also run migrations once per deploy, not once per
  API replica (ten replicas migrating at once would collide).
- The `pgdata` **volume** keeps your data when containers are removed.
- The API mounts `./backend/app` and runs with `--reload`, so code edits on
  your laptop restart the server instantly.

---

## 7. Code quality: Ruff, mypy, pre-commit

| Tool | Job | Runs |
|---|---|---|
| **Ruff** (`ruff check`) | Linter: bugs, unused imports, insecure code (`S` rules from Bandit) | pre-commit + CI |
| **Ruff** (`ruff format`) | Formatter: one consistent style, no style debates in code review | pre-commit + CI |
| **mypy --strict** | Static type checker: catches `None` errors and wrong types before running | CI |
| **pre-commit** | Runs Ruff and safety checks (private keys, huge files, bad YAML) on every `git commit` | your laptop |

Turn on pre-commit once on your laptop:

```bash
cd backend
uv run pre-commit install --config ../.pre-commit-config.yaml
```

---

## 8. CI with GitHub Actions (`.github/workflows/ci.yml`)

Runs on every push to `main` and every pull request. Three jobs run in
parallel:

1. **lint**: Ruff lint, Ruff format check, mypy.
2. **test**: starts throwaway **Postgres and Redis service containers**, runs
   migrations, checks they are reversible, then `pytest` with coverage. The
   build **fails under 80% coverage**.
3. **docker**: builds the production image, so a broken Dockerfile is caught
   before deploy day.

Also: `concurrency` cancels old runs when you push again, `permissions:
contents: read` gives the workflow the least access it needs, and caching
keeps runs fast.

---

## 9. Tests (`backend/tests/`)

- **Unit tests** need nothing running: liveness, and readiness returning 503
  when dependencies are down (faked with `monkeypatch`).
- **Integration tests** (marked `@pytest.mark.integration`) need real Postgres
  and Redis: readiness returning 200, and migrations matching models.

```bash
uv run pytest -m "not integration"   # fast, no Docker needed
docker compose up -d db redis        # start dependencies
uv run pytest --cov                  # everything, with coverage
```

Each test follows **Arrange, Act, Assert**: set up, make the call, check the
result.

---

## 10. Run it yourself (Windows)

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/),
   [Git](https://git-scm.com/download/win) and
   [uv](https://docs.astral.sh/uv/getting-started/installation/)
   (PowerShell: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`).
2. Clone the repo and start everything:
   ```powershell
   git clone https://github.com/21mohit-dotcom/Return_risk_Analyser.git
   cd Return_risk_Analyser
   docker compose up --build
   ```
3. Open http://localhost:8000/docs and try both health endpoints.
4. Stop the database container (`docker compose stop db`) and call
   `/api/v1/health/ready` again. You should get a 503. Start it again
   (`docker compose start db`). You have just tested readiness by hand.
5. Run the tests:
   ```powershell
   cd backend
   uv sync
   uv run pytest --cov
   ```

---

## 11. Exercises (do these before Phase 1)

1. Add a `GET /api/v1/version` endpoint that returns `{"version": "0.1.0"}`
   with a test. Run `uv run ruff check .`, `uv run mypy app tests`, `uv run pytest`.
2. Add a nullable `phone` column to `Customer`, generate a migration with
   `--autogenerate`, read the file, then `upgrade` and `downgrade` it.
   Then delete the migration and the column (we do not need it).
3. Break formatting on purpose (add extra spaces) and try to commit. Watch
   pre-commit fix it.
4. Open a pull request with exercise 1 and watch the three CI jobs run.

---

## 12. Interview questions you can now answer

- **Why Docker Compose?** One command reproduces the whole system on any
  laptop; dependencies (Postgres, Redis) are versioned like code.
- **Liveness vs. readiness?** See section 4.5.
- **How do you change a production database schema safely?** Alembic
  migrations, reviewed in a PR, tested for reversibility in CI, run once per
  deploy as a separate step.
- **Why a multi-stage Dockerfile?** Smaller image, no build tools in
  production, faster deploys, smaller attack surface.
- **Why a lock file?** Reproducible builds: the exact same versions everywhere.
- **What does your CI do?** Lint, type check, tests against real Postgres and
  Redis with a coverage gate, and a Docker build, on every PR.
- **Why mypy strict?** Type errors are caught before running; the code
  documents itself; refactors are safer.
