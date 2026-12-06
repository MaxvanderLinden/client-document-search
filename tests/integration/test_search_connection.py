"""A search must not hold a database connection while the model is asked (decision 9)."""

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import QueuePool

from client_document_search.config import Settings
from client_document_search.db import create_sessionmaker
from client_document_search.services.query_expansion import Concept
from client_document_search.services.search import search
from tests.fakes import FakeEmbedder

pytestmark = pytest.mark.integration


async def test_search_releases_its_connection_while_the_query_is_expanded(
    engine: AsyncEngine, settings: Settings
) -> None:
    pool = engine.pool
    assert isinstance(pool, QueuePool)
    # The suite's own rolled-back session already holds one.
    held_before = pool.checkedout()
    held_during: list[int] = []

    class CountingExpander:
        async def expand(self, query: str) -> Concept | None:
            held_during.append(pool.checkedout())
            return None

    # A real session from the pool, not the rolled-back one: only reads happen here.
    async with create_sessionmaker(engine)() as session:
        await search(session, "landlord", settings, FakeEmbedder(), expander=CountingExpander())

    assert held_during == [held_before]
