# Docker & deployment reference

## Dockerfile

- Multi-stage build with uv: install with `uv sync --locked --no-dev` in a
  builder stage, then copy the virtualenv into a slim `python:3.14` runtime
  stage.
- psycopg needs libpq. Either depend on `psycopg[binary]` or install `libpq5`
  in the runtime image.
- Run as a non-root user. No secrets or `.env` in the image (add a
  `.dockerignore` that excludes `.env`, `.venv`, caches and `.git`).
- Start with `fastapi run --entrypoint client_document_search.main:app`. The
  runtime image has no `pyproject.toml`, so the entrypoint is passed explicitly.
- If the design needs large artifacts (e.g. model weights), fetch them at build
  time, not on the first request.

## docker-compose.yml

- `db`: a Postgres image that includes every extension the migrations enable, a
  named volume, and a `pg_isready` healthcheck.
- `api`: `build: .`, `env_file: .env`, port `8000`,
  `depends_on: db: condition: service_healthy`. It runs `alembic upgrade head`
  before starting the server and has a healthcheck on `GET /health`.
- No hard-coded credentials beyond local-only defaults that `.env.example` also
  documents.

## Configuration

- `.env.example` lists every `Settings` field with a safe local default and a
  one-line comment.
- If a feature needs a third-party key, the README says so in Quick start and
  the app fails fast at startup with a clear message when the key is missing.

## Clean-clone check (definition of done #5)

```bash
git clone <repo> /tmp/check && cd /tmp/check
cp .env.example .env
docker compose up --build -d
curl -fsS localhost:8000/health
# then run the README example queries
```

## Deployment

The target and the way credentials are issued are recorded decisions (see
SKILL.md). Whatever the target, it runs the same image, gets its secrets from the
platform's secret store, and the README lists the URL and how reviewers get
credentials.
