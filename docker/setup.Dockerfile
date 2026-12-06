# syntax=docker/dockerfile:1
# One-shot "setup" image: downloads the data, trains the model and fills the
# database, so the demo works with nothing installed but Docker (handy on Windows).
#
#   docker compose --profile setup run --rm setup
#
# Unlike the API image it keeps the whole repository layout (ml/ and backend/ side
# by side), because the ml/ scripts find data/ and models/ relative to the repo root.

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1

# CatBoost and LightGBM need the OpenMP runtime library.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /repo
COPY ml/ ml/
COPY backend/ backend/
COPY docker/setup_demo.sh docker/setup_demo.sh
RUN --mount=type=cache,target=/root/.cache/uv \
    cd ml && uv sync --frozen --no-dev && cd ../backend && uv sync --frozen --no-dev

CMD ["sh", "docker/setup_demo.sh"]
