from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from client_document_search.config import Settings
from client_document_search.db import create_engine, get_session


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
