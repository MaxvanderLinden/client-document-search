import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search import models, schemas
from client_document_search.seed import SAMPLE_CLIENTS, SeedResult, seed
from tests.fakes import FakeEmbedder
from tests.integration.conftest import MakeClient

pytestmark = pytest.mark.integration

ALL_DOCUMENTS = sum(len(sample.documents) for sample in SAMPLE_CLIENTS)


async def test_seed_adds_every_sample(db_session: AsyncSession) -> None:
    assert await seed(db_session, FakeEmbedder()) == SeedResult(len(SAMPLE_CLIENTS), ALL_DOCUMENTS)


async def test_seed_run_twice_adds_nothing_the_second_time(db_session: AsyncSession) -> None:
    await seed(db_session, FakeEmbedder())

    assert await seed(db_session, FakeEmbedder()) == SeedResult(0, 0)


async def test_seed_existing_client_gets_only_missing_documents(
    db_session: AsyncSession, make_client: MakeClient
) -> None:
    await make_client(email="john.doe@neviswealth.com")

    result = await seed(db_session, FakeEmbedder())

    assert result == SeedResult(len(SAMPLE_CLIENTS) - 1, ALL_DOCUMENTS)


async def test_seed_data_answers_the_brief_examples(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await seed(db_session, FakeEmbedder())

    by_domain = (await client.get("/search", params={"q": "NevisWealth"})).json()
    address_proof = (await client.get("/search", params={"q": "address proof"})).json()

    assert [r["client"]["email"] for r in by_domain if r["type"] == "client"] == [
        "john.doe@neviswealth.com"
    ]
    titles = [r["document"]["title"] for r in address_proof if r["type"] == "document"]
    assert "Limmat Energie invoice March 2026" in titles


async def test_seed_gives_sample_clients_their_fixed_ids(db_session: AsyncSession) -> None:
    await seed(db_session, FakeEmbedder())

    rows = await db_session.execute(select(models.Client.email, models.Client.id))
    assert dict(rows.all()) == {sample.client.email: sample.id for sample in SAMPLE_CLIENTS}
    # The id Swagger's examples use is John Doe's.
    assert SAMPLE_CLIENTS[0].client.email == "john.doe@neviswealth.com"
    assert SAMPLE_CLIENTS[0].id == schemas.EXAMPLE_CLIENT_ID


async def test_seed_gives_sample_documents_their_fixed_ids(db_session: AsyncSession) -> None:
    await seed(db_session, FakeEmbedder())

    rows = await db_session.execute(select(models.Document.title, models.Document.id))
    assert dict(rows.all()) == {
        sample.document.title: sample.id for client in SAMPLE_CLIENTS for sample in client.documents
    }
    # The document the README and Swagger summary examples use is John Doe's bill.
    assert SAMPLE_CLIENTS[0].documents[0].id == schemas.EXAMPLE_DOCUMENT_ID
