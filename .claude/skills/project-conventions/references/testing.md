# Testing reference

## Running

```bash
uv run pytest -m "not integration"          # unit only, no Docker needed
docker compose up -d db && uv run pytest     # everything
```

Async tests use **pytest-asyncio** (add it to the `dev` dependency group).
Register the marker and the mode in `pyproject.toml`:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
markers = ["integration: requires Postgres (docker compose up -d db)"]
asyncio_mode = "auto"
```

An async engine is tied to the event loop that created it. Either create the
engine per test, or run the engine fixture **and** the tests on one
session-scoped loop (pytest-asyncio's loop-scope settings; check the installed
version's docs for the exact option names). Otherwise you'll see
"attached to a different loop" errors.

CI needs a `services: postgres` block using a Postgres image with every
extension the migrations enable, so the integration tests run there too.

## Fakes (`tests/fakes.py`)

Tests must be deterministic and offline. Every `Protocol` that wraps an external
service or model gets a fake here. A fake must:

- **Satisfy the same storage constraints as the real implementation.** For
  example, if the design stores fixed-size vectors, the fake returns that exact
  size (read it from `Settings`), or integration inserts fail.
- **Make the assignment examples pass by construction**, for example with a
  small synonym table, so tests check the pipeline and not a model.
- **Give unrelated input a well-defined result.** No empty or all-zero output
  that produces NaN scores or crashes.

Use fakes to test the *pipeline* (storage, ranking, cutoffs, response shape).
How good the real implementation is belongs in one optional smoke test
(`@pytest.mark.slow`, skipped by default) or a documented manual check, not the
main suite.

## Fixtures (`tests/conftest.py`)

- `settings` builds a `Settings` that points at `TEST_DATABASE_URL`.
- `db_session` yields an `AsyncSession` inside an outer transaction that's rolled
  back afterwards. Services call `commit()`, so the session must turn those into
  savepoints, or the data really is committed:

  ```python
  @pytest.fixture
  async def db_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
      async with engine.connect() as conn:
          await conn.begin()
          session = AsyncSession(
              bind=conn,
              join_transaction_mode="create_savepoint",
              expire_on_commit=False,  # match the app's sessionmaker options
          )
          try:
              yield session
          finally:
              await session.close()
              await conn.rollback()
  ```

- `app` comes from `create_app()` with `dependency_overrides` for `get_session` →
  `db_session` and for each external dependency → its fake.
- `client` is `httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")`.
- Factories: `make_client(**overrides)` / `make_document(client_id, **overrides)`
  create through the **service layer** (not raw SQL), so the data looks exactly
  like data the API creates.

Clear `app.dependency_overrides` in fixture teardown.

## What a good test looks like

```python
@pytest.mark.integration
async def test_create_document_for_unknown_client_returns_404(client: AsyncClient) -> None:
    response = await client.post(
        f"/clients/{uuid4()}/documents", json={"title": "x", "content": "y"}
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Client not found"}
```

- Arrange / act / assert separated by blank lines.
- Assert on the **whole** response body when it's small, not one field at a time.
- Use `pytest.mark.parametrize` with `ids=` for validation edge cases instead of
  copy-pasted tests.
- Never `time.sleep`. For timestamps, assert type and timezone, or freeze time.

## Edge-case checklist

| Area | Cases |
|---|---|
| POST /clients | missing required field, invalid email, duplicate email (case-insensitive) → 409, empty `social_links`, very long description |
| POST /clients/{id}/documents | unknown id → 404, malformed id → 422, empty content, large content |
| GET /clients/{id} | unknown id → 404, malformed id → 422, body equals the POST 201 body and the 201's `Location` points here |
| GET /clients/{id}/documents/{doc_id} | unknown document → 404, unknown client → same 404, document under another client → 404, malformed client or document id → 422, body equals the POST 201 body and the 201's `Location` points here |
| GET /search | missing `q`, `q="   "`, over-long `q` → 422; no matches → `[]`; result bound respected; case and unicode (`Zoë`); special characters (`%`, `_`, `'`, `\`) matched literally, not as patterns; client and document results both reachable and in the order `docs/decisions.md` describes |
| GET /health | 200 with the DB up |
