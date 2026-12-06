---
name: project-conventions
description: House rules for the client-document-search API (FastAPI + SQLAlchemy + Postgres). Use whenever adding or changing code, tests, migrations, docker-compose, or the README/API docs in this repo — covers package layout, layering, error handling, testing strategy, documentation standards, and how design decisions are made and recorded.
---

# Project conventions: client-document-search

A search API for wealth advisors: endpoints to create clients and their
documents, plus `GET /search` across both. The codebase is a take-home for a
senior role. **The bar is clarity a reviewer can follow in 15 minutes.** Prefer
the simple, explicit solution and write down the tradeoff rather than adding
machinery.

Use the `fastapi` skill for FastAPI/Pydantic API details. It is FastAPI's own
skill, shipped in the package: `.claude/skills/fastapi` links to it in `.venv`, so
it is there after `uv sync`. Where it conflicts with this skill, **this skill wins**:

- SQLAlchemy 2.x, not SQLModel. ORM models and API schemas stay separate (see
  layering rules).
- `pyright` in strict mode, not mypy or ty. pyright
  is the engine behind VS Code's Pylance and reads `[tool.pyright]` in
  `pyproject.toml`, so the editor shows the same errors.
- Async path operations and an async DB session throughout. Don't call blocking
  code (sync SDKs, CPU-heavy work) directly inside `async def`. Offload it with
  `run_in_threadpool` or Asyncer.
- Ignore its FastAPI Cloud guidance unless `docs/decisions.md` picks it as the
  deployment target.

## Design decisions belong to the user

This skill does **not** decide the search design or the assignment's open
questions. `docs/decisions.md` is the source of truth. Before implementing
anything that depends on one of the topics below, read it. If the decision
isn't recorded there:

1. **Stop and ask the user.** Give 2–3 options with their tradeoffs and a
   recommendation. Never pick one silently or "just to get started".
2. Once the user decides, record it in `docs/decisions.md`, in the format its
   header describes, in the same change as the code that depends on it.

These topics are recorded there now. Changing one is a new decision, so it
follows the same two steps:

- How clients are matched on name, email, and description, and how those
  matches are ranked.
- How documents are matched on similar terms: the approach, any model or
  provider, and the storage/index it needs.
- Whether and how client and document results are combined and ordered, and the
  shape of a search result item beyond the spec's `object`.
- Relevance cutoffs, result limits, and handling of long documents.
- Document summaries: whether to build them, when they're computed, and what
  happens without external services.
- The deployment target and how API credentials are issued.

## Package layout

This is the core skeleton. Modules added since (auth, the embedder, the summariser,
the query expander, the search services, `seed.py`, `timing.py`) are named after what
they do. The README's "Project structure" lists every one and is the current tree:
when you add, move or remove a module, update it there, not here. Add a new module
only once the design it depends on is recorded, in a file named after what it does.
Outside `src/`, the repository also has `evaluation/`, `deploy/`, `scripts/` and
`compose.prod.yml`; the README describes them too.

```
src/client_document_search/
  main.py            # create_app() factory + module-level `app`; wiring only
  config.py          # Settings (pydantic-settings), read once, injected
  db.py              # engine, sessionmaker, get_session dependency
  models.py          # SQLAlchemy ORM models (Client, Document)
  schemas.py         # Pydantic request/response models (API contract)
  errors.py          # domain exceptions
  api/
    clients.py       # POST/GET /clients, POST/GET /clients/{id}/documents[/{doc_id}]
    search.py        # GET /search
    health.py        # GET /health
  services/
    clients.py       # business rules: create/get client, add/get document
    search.py        # search orchestration, per docs/decisions.md
migrations/          # alembic
tests/
  conftest.py
  fakes.py           # deterministic fakes for every external dependency
  unit/              # no DB, no network
  integration/       # real Postgres via docker compose
docs/
  decisions.md       # ADR-style log of decisions and tradeoffs
```

Split a file only when it gets past ~300 lines or has two clear jobs. Don't
create empty layers "for later".

## Layering rules

- **Routers** parse input, call one service function, and map domain errors to
  HTTP. No SQL and no business logic in routers.
- **Services** hold the logic and take their dependencies (session, external
  clients) as arguments. They raise domain exceptions (`ClientNotFoundError`,
  `DuplicateEmailError`), never `HTTPException`.
- **ORM models never leave the service layer unconverted.** Routers return
  Pydantic schemas (return annotation, or `response_model=` when they differ).
- **Anything that calls an external service or loads a model goes behind a
  `Protocol`.** Pick the implementation in `main.py`/dependencies so tests can
  inject a deterministic fake. Never call the network or load a model at import
  time.
- Config comes only from `Settings`. No `os.environ` reads anywhere else.

## API contract

- Follow the assignment's OpenAPI spec exactly for paths, field names and
  required fields. **Extend responses; never rename or drop spec fields.**
- Status codes:
  - `201` on create, with the created resource in the body.
  - `404` for an unknown client id.
  - `409` for a duplicate client email.
  - `422` for validation errors (FastAPI's default body). Routes that can return it
    document it with `validation_error_response(...)` (`api/validation.py`), so `/docs`
    shows a realistic example, not FastAPI's `"string"` placeholder.
  - `200` with `[]` for a search with no matches. An empty search is not a 404.
- `q` must be non-empty after stripping whitespace and has a maximum length
  (`MAX_QUERY_CHARS` in `schemas.py`). Both are enforced with `422` by the
  parameter's type, so `/docs` shows the limits.
- Search results are always bounded. How (fixed cap or `limit` param) is a
  recorded decision.
- Whatever shape the search result items take, they are typed Pydantic models,
  never bare `dict`, so `/docs` shows the real contract.
- IDs are UUIDs serialized as strings. Timestamps are timezone-aware UTC
  (ISO 8601).
- Errors use FastAPI's `{"detail": ...}` shape everywhere, with no custom
  envelope.
- Every route has a `summary`, a `tags` entry, and `responses=` for its non-2xx
  codes, so `/docs` is complete without extra work.
- `GET /health` returns `200` when the app can reach the database. It's used by
  the compose and deployment healthchecks.
- If API credentials are added, they come from `Settings` and protect every
  route except `/health` and the docs.

## Database & migrations

- SQLAlchemy 2.x typed style (`Mapped[...]`, `mapped_column`). Async engine with
  psycopg 3.
- Every schema change goes through an Alembic migration. Never use
  `create_all` in app code (tests may use migrations or `create_all`; pick one
  and keep it consistent).
- Migrations enable any Postgres extensions they rely on explicitly and create
  the indexes the queries rely on.
- **Every migration passes Squawk** (`uv run python scripts/lint_migrations.py`,
  which renders each revision to SQL and lints it on its own). Squawk's usual
  findings and the fixes it accepts:
  - `prefer-text-field`: use `sa.Text()`, not `sa.String(n)`. Enforce lengths in
    the Pydantic schema or with a `CHECK` constraint.
  - `prefer-timestamp-tz`: `sa.DateTime(timezone=True)`.
  - `prefer-bigint-over-int`: `sa.BigInteger()` for integer columns.
  - `require-concurrent-index-creation` on an existing table:
    `postgresql_concurrently=True` inside `with op.get_context().autocommit_block():`.
  - `adding-required-field` / `adding-not-nullable-field` on an existing table:
    add it nullable, backfill, then set `NOT NULL` in a later step.
- `migrations/env.py` sets `lock_timeout` and `statement_timeout` for every
  migration. Don't override them per migration without a recorded reason.
- Don't silence a Squawk rule. If one really doesn't apply, exclude it in
  `.squawk.toml` with a comment and record why in `docs/decisions.md`.
- `email` is unique case-insensitively (stored lower-cased). Enforce it with the
  database constraint and map the `IntegrityError` to `DuplicateEmailError`.
  Don't check-then-insert, which races.

## Typing & style

- `pyright` (strict) and the ruff config in `pyproject.toml`
  must pass. Don't add `# type: ignore`, `# pyright: ignore` or `noqa` without a
  trailing reason comment.
- Docstrings only where the *why* isn't obvious, especially on ranking and
  threshold choices. Don't write docstrings that repeat the function name.
- Tunable numbers (thresholds, limits, sizes) live in `Settings` or as named
  constants with a one-line justification.

## Testing

See [references/testing.md](references/testing.md) for fixtures and examples.
In short:

- **Unit** (`tests/unit/`): service logic with fakes, schema validation, and any
  pure ranking/merging functions. Fast, with no I/O.
- **Integration** (`tests/integration/`, marked `@pytest.mark.integration`):
  real Postgres, run through the HTTP API with `httpx.AsyncClient`. Each test is
  isolated with a rolled-back transaction.
- **Never call a real external service (model API, LLM) in tests.** Use the
  fakes in `tests/fakes.py`.
- Every assignment example is its own named test. These are requirements,
  whatever the implementation:
  - `test_search_by_email_domain_finds_client` ("NevisWealth" →
    john.doe@neviswealth.com)
  - `test_search_address_proof_finds_utility_bill_document`
- For every endpoint, cover the edge cases in the testing reference's checklist.
- Test names read as behaviour: `test_<action>_<condition>_<expected>`.

## Docker & deployment

See [references/docker.md](references/docker.md). `docker compose up --build`
from a clean clone must give a working API with migrations applied.

## Documentation

- `README.md` follows [references/readme-template.md](references/readme-template.md).
  Every example request/response in it must have been run against the
  docker-compose stack. Don't hand-write responses.
- `docs/decisions.md` records every topic from "Design decisions belong to the
  user" once it's decided, plus any other real tradeoff.
- Swagger at `/docs` is the API reference. The README links to it and doesn't
  duplicate it.

## Definition of done (check before every commit)

1. `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest`
   all pass (integration tests need `docker compose up -d db`), and so does
   `uv run python scripts/lint_migrations.py` when migrations changed. CI runs
   the same commands. The `.githooks/pre-commit` hook runs the fast subset
   (everything except integration tests) and blocks the commit if it fails.
2. New behaviour has a test. A bug fix comes with a test that fails without the fix.
3. Every design decision the change depends on is recorded in `docs/decisions.md`.
4. A new or changed endpoint is reflected in the README examples if it's user-facing.
5. `docker compose up` still works from a clean clone (migrations run on start).
6. No secrets committed. `.env.example` lists every setting.
