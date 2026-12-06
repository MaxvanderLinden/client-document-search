"""What a caller gets when the database, or anything else, fails. No database needed."""

import asyncio
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import exc
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search.config import Settings
from client_document_search.db import create_engine, create_sessionmaker, get_session

# Nothing listens on port 1, so a connection is refused at once.
UNREACHABLE = "postgresql+psycopg://app:app@127.0.0.1:1/app"


def use_database(app: FastAPI, url: str) -> None:
    """Point the app at `url` through the real engine, as the lifespan would."""
    sessionmaker = create_sessionmaker(create_engine(Settings(database_url=url)))

    async def session() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as open_session:
            yield open_session

    app.dependency_overrides[get_session] = session


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/search?q=passport", None),
        ("GET", f"/clients/{uuid4()}", None),
        ("POST", "/clients", {"first_name": "A", "last_name": "B", "email": "a@example.com"}),
        ("POST", f"/clients/{uuid4()}/documents", {"title": "t", "content": "c"}),
        ("GET", f"/clients/{uuid4()}/documents/{uuid4()}/summary", None),
        ("GET", "/health", None),
    ],
    ids=["search", "get-client", "create-client", "add-document", "summary", "health"],
)
async def test_request_with_database_unreachable_returns_503(
    app: FastAPI, client: AsyncClient, method: str, path: str, body: dict[str, str] | None
) -> None:
    use_database(app, UNREACHABLE)

    response = await client.request(method, path, json=body)

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


async def test_request_to_a_database_that_never_answers_gives_up(
    app: FastAPI, client: AsyncClient
) -> None:
    connections: list[asyncio.StreamWriter] = []

    async def accept_and_say_nothing(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        connections.append(writer)

    server = await asyncio.start_server(accept_and_say_nothing, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    use_database(app, f"postgresql+psycopg://app:app@127.0.0.1:{port}/app")
    try:
        # Fails the test rather than hanging it if the connect timeout is ever lost.
        async with asyncio.timeout(10):
            response = await client.get("/search", params={"q": "passport"})
    finally:
        for writer in connections:
            writer.close()
        server.close()

    assert response.status_code == 503


class FailingSession:
    def __init__(self, error: Exception) -> None:
        self.error = error

    async def execute(self, *_args: object) -> None:
        raise self.error


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (exc.TimeoutError("no free connection"), 503, "Database unavailable"),
        (RuntimeError("a bug"), 500, "Internal server error"),
    ],
    ids=["pool-exhausted", "unexpected-error"],
)
async def test_failure_returns_a_json_detail(
    app: FastAPI, error: Exception, status: int, detail: str
) -> None:
    app.dependency_overrides[get_session] = lambda: FailingSession(error)
    # An unexpected error is re-raised for the server to log, after the response is sent.
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/search", params={"q": "passport"})

    assert response.status_code == status
    assert response.json() == {"detail": detail}
