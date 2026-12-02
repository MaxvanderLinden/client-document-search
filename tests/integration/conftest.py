from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from psycopg import sql
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from client_document_search import schemas
from client_document_search.config import Settings
from client_document_search.db import create_engine, get_session
from client_document_search.services import clients
from tests.fakes import FakeEmbedder

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


@pytest.fixture(scope="session")
def alembic_config(database_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.attributes["database_url"] = database_url
    config.attributes["configure_logger"] = False
    return config


def _create_database_if_missing(database_url: str) -> None:
    url = make_url(database_url)
    with (
        psycopg.connect(
            url.set(drivername="postgresql", database="postgres").render_as_string(
                hide_password=False
            ),
            autocommit=True,
        ) as conn,
    ):
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (url.database,))
        if exists.fetchone() is None:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(str(url.database))))


@pytest.fixture(scope="session", autouse=True)
def _migrate_test_database(database_url: str, alembic_config: Config) -> None:
    _create_database_if_missing(database_url)
    # Sync on purpose: env.py starts its own event loop with asyncio.run().
    command.upgrade(alembic_config, "head")


@pytest.fixture
async def engine(settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(settings)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Session inside an outer transaction that is rolled back after the test.

    `create_savepoint` turns the services' commit() calls into savepoints, so
    nothing a test writes outlives it.
    """
    async with engine.connect() as conn:
        await conn.begin()
        session = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await conn.rollback()


@pytest.fixture(autouse=True)
def _use_db_session(app: FastAPI, db_session: AsyncSession) -> None:
    app.dependency_overrides[get_session] = lambda: db_session


MakeClient = Callable[..., Awaitable[schemas.Client]]


@pytest.fixture
def make_client(db_session: AsyncSession) -> MakeClient:
    """Create a client through the service layer, so it matches what the API stores."""

    async def make(**overrides: object) -> schemas.Client:
        data = {
            "first_name": "John",
            "last_name": "Doe",
            "email": f"client-{uuid4().hex[:12]}@example.com",
            **overrides,
        }
        return await clients.create_client(db_session, schemas.ClientCreate.model_validate(data))

    return make


MakeDocument = Callable[..., Awaitable[schemas.Document]]


@pytest.fixture
def make_document(db_session: AsyncSession, make_client: MakeClient) -> MakeDocument:
    """Add a document through the service layer, embedded with the fake embedder.

    Without `client_id`, each document gets a new client.
    """

    async def make(title: str, content: str, client_id: UUID | None = None) -> schemas.Document:
        owner_id = client_id or (await make_client()).id
        data = schemas.DocumentCreate(title=title, content=content)
        return await clients.add_document(db_session, owner_id, data, FakeEmbedder())

    return make
