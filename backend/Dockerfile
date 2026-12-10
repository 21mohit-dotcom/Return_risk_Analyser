# syntax=docker/dockerfile:1
# Multi-stage build:
#   1. "builder" installs dependencies with uv into a virtualenv.
#   2. "runtime" copies only that virtualenv + our code into a slim image.
# The final image has no compiler, no uv, no dev tools: smaller and safer.
#
# Build from the REPOSITORY ROOT (the API installs the ml/ package too):
#   docker build -f backend/Dockerfile .

FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

# The ml/ package (features, model class, rules) is a dependency of the API.
COPY ml/pyproject.toml ml/uv.lock ml/README.md /app/ml/
COPY ml/src /app/ml/src

# Install dependencies FIRST, from the lock file only. Docker caches this layer,
# so editing API code does not reinstall every package on each build.
# --no-editable copies ml/ into the virtualenv, so the runtime image needs no ml/ folder.
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --no-install-project

COPY backend/ ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable


FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/backend/.venv/bin:$PATH"
WORKDIR /app/backend

# CatBoost and LightGBM need the OpenMP runtime library.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Never run as root inside a container.
RUN useradd --create-home --uid 1000 appuser
COPY --from=builder --chown=appuser:appuser /app/backend /app/backend
# Empty, writable models/ folder: the API downloads the model here on a cloud host.
RUN mkdir -p /app/models && chown appuser:appuser /app/models
USER appuser

# The trained model is read from /app/models/returnguard_model.joblib (MODEL_PATH).
# docker compose mounts ./models there. On Render the folder starts empty and the API
# downloads it once at startup from MODEL_BUNDLE_URL (see app/ml/bundle.py).
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
