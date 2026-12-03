import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url

from client_document_search.config import Settings
from client_document_search.embeddings import Model2VecEmbedder
from client_document_search.main import create_app
from tests.fakes import FakeEmbedder


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    # Skipped rather than deselected by default, so `-m "not integration"` and
    # friends don't pull them back in.
    if "slow" in (config.getoption("markexpr") or ""):
        return
    skip = pytest.mark.skip(reason="loads the real embedding model; run with -m slow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def database_url() -> str:
    # Defaults to `<dev database>_test` on the server from `docker compose up -d db`, so
    # tests never migrate the dev database. CI sets its own.
    if url := os.environ.get("TEST_DATABASE_URL"):
        return url
    dev_url = make_url(Settings().database_url)
    return dev_url.set(database=f"{dev_url.database}_test").render_as_string(hide_password=False)


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url)


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    app = create_app(settings, embedder=FakeEmbedder())
    yield app
    app.dependency_overrides.clear()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    # ASGITransport doesn't run the lifespan, so every test overrides get_session.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture(scope="session")
def real_embedder() -> Model2VecEmbedder:
    """The configured model, loaded once. Only for tests marked `slow`."""
    return Model2VecEmbedder(Settings().embedding_model)
