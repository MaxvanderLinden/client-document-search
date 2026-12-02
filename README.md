# Client Document Search API

A search API over wealth-advisor clients and their documents.

Work in progress. Design decisions and their tradeoffs are recorded in
[docs/decisions.md](docs/decisions.md).

## Sample data

Load five fictional clients and ten KYC documents (running it again adds only what
is missing):

```bash
docker compose up -d --build
docker compose exec api python -m client_document_search.seed
```

The data is in [seed.py](src/client_document_search/seed.py), with the search each
document demonstrates.

## Development

You need [Docker](https://docs.docker.com/get-docker/) with Compose, and
[uv](https://docs.astral.sh/uv/getting-started/installation/). uv installs the
pinned Python version and every dependency, including the Postgres client
library, so nothing else is needed on the host.

```bash
uv sync                                  # Python 3.14 + locked dependencies
docker compose up -d --wait db           # Postgres on localhost:5432
uv run pytest                            # unit + integration tests
uv run pytest -m "not integration"       # unit tests only, no database
uv run pytest -m slow                    # the real embedding model (downloads it once)
```

Integration tests apply the migrations to the database themselves. Each test runs
inside a transaction that is rolled back afterwards, so nothing it writes is kept.
Tests run against a separate `app_test` database on the same server (created
automatically), never the dev database. To use another database, set `TEST_DATABASE_URL`.

The full check that CI runs:

```bash
uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest
uv run python scripts/lint_migrations.py
```

Type checking is pyright in strict mode. pyright is the engine behind VS Code's
Pylance and reads `[tool.pyright]` in `pyproject.toml`, so the editor shows the same
errors as CI.

To run the fast checks (everything except integration tests) before every commit:

```bash
git config core.hooksPath .githooks
```
