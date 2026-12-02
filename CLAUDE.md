# client-document-search

Take-home assignment for a senior backend role: a FastAPI search API over clients
and their documents.

- For any change to code, tests, migrations, Docker or docs, follow the
  `project-conventions` skill (`.claude/skills/project-conventions/`).
- The search design is not decided in code or skills. `docs/decisions.md` is the
  source of truth. If a decision you need isn't recorded there, ask before
  implementing.
- Before every commit, this must pass (integration tests need `docker compose up -d db`):
  `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pyright && uv run pytest`
  and, when migrations changed, `uv run python scripts/lint_migrations.py`
