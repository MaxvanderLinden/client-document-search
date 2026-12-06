# syntax=docker/dockerfile:1

FROM python:3.14-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.11 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0
WORKDIR /app

# Dependencies first, so code changes don't invalidate this layer.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable


FROM python:3.14-slim
# psycopg (pure-Python build) needs the libpq client library.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 1001 --no-create-home app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

# The embedding model is downloaded at build time, so the container starts without
# reaching Hugging Face, and every container of an image uses the same model.
ARG EMBEDDING_MODEL=minishlab/potion-retrieval-32M
ENV HF_HOME=/app/models \
    EMBEDDING_MODEL=${EMBEDDING_MODEL}
# Readable by the unprivileged user that runs the app; some cache files are 0600.
RUN python -c "from model2vec import StaticModel; StaticModel.from_pretrained('${EMBEDDING_MODEL}')" \
    && chmod -R a+rX /app/models
ENV HF_HUB_OFFLINE=1

USER app
EXPOSE 8000
# Migrate, then replace the shell with the server so it receives signals. uvicorn rather
# than `fastapi run`, to turn off the access log: it records every search query, which
# can name a client (docs/decisions.md, decision 7).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn client_document_search.main:app --host 0.0.0.0 --port 8000 --no-access-log"]
