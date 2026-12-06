# Docker & deployment reference

## Dockerfile

- Multi-stage build with uv: install with `uv sync --locked --no-dev` in a
  builder stage, then copy the virtualenv into a slim `python:3.14` runtime
  stage.
- psycopg needs libpq. Either depend on `psycopg[binary]` or install `libpq5`
  in the runtime image.
- Run as a non-root user. No secrets or `.env` in the image (add a
  `.dockerignore` that excludes `.env`, `.venv`, caches and `.git`).
- Start with `uvicorn client_document_search.main:app --no-access-log`, not
  `fastapi run`: the access log would record every search query.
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
- If a feature needs a third-party key, the README says so and the app still
  starts without it: summaries answer `503` (decision 6). Startup fails only when
  a setting asks for what is missing, such as `QUERY_EXPANSION` without a key.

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
SKILL.md). The deployment runs the same image, keeps its secrets in the server's
`.env`, never in the repository or the image (decision 7), and the README lists
the URL and how reviewers get credentials.
