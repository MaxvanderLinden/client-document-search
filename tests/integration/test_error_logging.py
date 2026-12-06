"""A database error must not put a query, an email or a document in the logs (decision 7)."""

import logging

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.integration


async def test_database_error_message_leaves_out_the_parameters(db_session: AsyncSession) -> None:
    divide_by_zero = text("SELECT 1 / (length(:q) - length(:q))")

    with pytest.raises(DBAPIError) as raised:
        await db_session.execute(divide_by_zero, {"q": "Mueller passport"})

    assert "Mueller" not in str(raised.value)


async def test_search_with_a_database_error_returns_500_and_logs_no_query(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # Postgres quotes the value in this error's own message, not only in the parameters.
    async def broken(session: AsyncSession, query: str, **_: object) -> None:
        await session.execute(text("SELECT CAST(:q AS integer)"), {"q": query})

    monkeypatch.setattr("client_document_search.services.search.find_clients", broken)
    caplog.set_level(logging.INFO, logger="client_document_search")

    response = await client.get("/search", params={"q": "Mueller passport"})

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "InvalidTextRepresentation" in caplog.text
    assert "Mueller" not in caplog.text
