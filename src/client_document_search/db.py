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

# Seconds to wait for a new connection, so a server that accepts but never answers
# fails the request instead of holding it. libpq's minimum is 2.
CONNECT_TIMEOUT_SECONDS = 3
# Seconds a request waits for a free pooled connection before a 503. SQLAlchemy's
# default is 30, far longer than any search here takes.
POOL_TIMEOUT_SECONDS = 5


def create_engine(settings: Settings) -> AsyncEngine:
    # pre_ping drops connections that died while idle (e.g. after a DB restart).
    return create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_timeout=POOL_TIMEOUT_SECONDS,
        # Errors get logged: keep queries, emails and document text out of them.
        hide_parameters=True,
        connect_args={
            "connect_timeout": CONNECT_TIMEOUT_SECONDS,
            # Set for the whole connection, so no query can forget it.
            "options": f"-c statement_timeout={round(settings.statement_timeout_seconds * 1000)}",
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
