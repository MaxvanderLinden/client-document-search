from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from client_document_search.config import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    # pre_ping drops connections that died while idle (e.g. after a DB restart).
    return create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        # Set for the whole connection, so no query can forget it.
        connect_args={
            "options": f"-c statement_timeout={round(settings.statement_timeout_seconds * 1000)}"
        },
    )


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def ping(session: AsyncSession) -> None:
    await session.execute(text("SELECT 1"))
