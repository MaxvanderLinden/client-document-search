import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from client_document_search.config import Settings
from client_document_search.main import create_app

# Defaults to the database from `docker compose up -d db`; CI sets its own.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", Settings().database_url)


@pytest.fixture
def settings() -> Settings:
    return Settings(database_url=TEST_DATABASE_URL)


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    app = create_app(settings)
    yield app
    app.dependency_overrides.clear()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    # ASGITransport doesn't run the lifespan, so every test overrides get_session.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
