"""A statement past `statement_timeout_seconds` is cancelled, and a search answers 503.

The timeout is shortened for this module, so a `pg_sleep` stands in for a search that
a large corpus has made slow.
"""

import logging
import time

import pytest
from httpx import AsyncClient
from psycopg import errors as pg_errors
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search.config import Settings
from client_document_search.db import create_engine

pytestmark = pytest.mark.integration

TIMEOUT_SECONDS = 0.3
SLOW = "SELECT pg_sleep(5)"


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, statement_timeout_seconds=TIMEOUT_SECONDS)


async def test_database_cancels_a_statement_past_the_timeout(db_session: AsyncSession) -> None:
    started = time.perf_counter()

    with pytest.raises(DBAPIError) as raised:
        await db_session.execute(text(SLOW))

    assert isinstance(raised.value.orig, pg_errors.QueryCanceled)
    assert time.perf_counter() - started < 2


async def test_engine_defaults_to_a_five_second_timeout(database_url: str) -> None:
    engine = create_engine(Settings(database_url=database_url))
    try:
        async with engine.connect() as connection:
            value = (await connection.execute(text("SHOW statement_timeout"))).scalar_one()
    finally:
        await engine.dispose()

    assert value == "5s"


async def test_search_that_runs_past_the_timeout_returns_503_and_logs_no_query(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def slow(session: AsyncSession, *args: object, **kwargs: object) -> None:
        await session.execute(text(SLOW))

    monkeypatch.setattr("client_document_search.services.search.find_clients", slow)
    caplog.set_level(logging.INFO, logger="client_document_search")

    response = await client.get("/search", params={"q": "Hans Larsen estate"})

    assert response.status_code == 503
    assert response.json() == {"detail": "The search took too long; try a more specific query"}
    [message] = [r.getMessage() for r in caplog.records if "timed out" in r.getMessage()]
    assert message.startswith("search timed out query_words=3 clients_ms=")
    assert "Larsen" not in message


async def test_search_does_not_hide_other_database_errors(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(session: AsyncSession, *args: object, **kwargs: object) -> None:
        raise OperationalError("SELECT 1", {}, pg_errors.AdminShutdown("shutting down"))

    monkeypatch.setattr("client_document_search.services.search.find_clients", broken)

    response = await client.get("/search", params={"q": "anything"})

    # Not the "took too long" 503, which would hide what happened.
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
