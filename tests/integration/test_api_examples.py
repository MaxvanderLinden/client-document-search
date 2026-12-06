"""The examples in Swagger work: sent to the API, they do what the docs say.

The search examples run against the sample data with the real model: with the fake,
`home appraisal` would only find the valuation because the fake was told they match.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search.api.search import QUERY_EXAMPLES
from client_document_search.embeddings import Model2VecEmbedder
from client_document_search.seed import seed
from client_document_search.summaries import get_summariser
from tests.fakes import FakeEmbedder, FakeSummariser

pytestmark = pytest.mark.integration

type Results = list[dict[str, Any]]


async def test_create_examples_are_accepted(client: AsyncClient) -> None:
    schemas = (await client.get("/openapi.json")).json()["components"]["schemas"]
    [client_example] = schemas["ClientCreate"]["examples"]
    [document_example] = schemas["DocumentCreate"]["examples"]

    created = await client.post("/clients", json=client_example)
    assert created.status_code == 201
    added = await client.post(f"/clients/{created.json()['id']}/documents", json=document_example)
    assert added.status_code == 201


async def test_client_id_examples_exist_after_seeding(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await seed(db_session, FakeEmbedder())
    spec = (await client.get("/openapi.json")).json()
    [document_example] = spec["components"]["schemas"]["DocumentCreate"]["examples"]
    [client_id] = spec["paths"]["/clients/{client_id}/documents"]["post"]["parameters"]

    for example in client_id["examples"].values():
        added = await client.post(f"/clients/{example['value']}/documents", json=document_example)
        assert added.status_code == 201


@pytest.mark.parametrize(
    "path",
    [
        "/clients/{client_id}",
        "/clients/{client_id}/documents/{document_id}",
        "/clients/{client_id}/documents/{document_id}/summary",
    ],
)
async def test_get_examples_exist_after_seeding(
    client: AsyncClient, app: FastAPI, db_session: AsyncSession, path: str
) -> None:
    app.dependency_overrides[get_summariser] = FakeSummariser
    await seed(db_session, FakeEmbedder())
    spec = (await client.get("/openapi.json")).json()
    # Each id's examples are keyed by name; examples with the same name go together.
    examples = {p["name"]: p["examples"] for p in spec["paths"][path]["get"]["parameters"]}
    names = examples["client_id"].keys()
    assert names

    for name in names:
        ids = {param: by_name[name]["value"] for param, by_name in examples.items()}
        response = await client.get(path.format(**ids))
        assert response.status_code == 200


def _clients(results: Results) -> list[str]:
    return [r["client"]["email"] for r in results if r["type"] == "client"]


def _document(results: Results, title: str) -> dict[str, Any]:
    [document] = [r for r in results if r["type"] == "document" and r["document"]["title"] == title]
    return document


def _finds_client_by_email_domain(results: Results) -> None:
    assert _clients(results) == ["john.doe@neviswealth.com"]


def _finds_utility_bill_by_concept(results: Results) -> None:
    bill = _document(results, "Limmat Energie invoice March 2026")
    assert bill["expanded_from"] == ["proof of address"]


def _finds_valuation_by_meaning_alone(results: Results) -> None:
    valuation = _document(results, "Property valuation report")
    assert valuation["matched_on"] == ["meaning"]


def _finds_nothing(results: Results) -> None:
    assert results == []


# What each example's description promises. A new example fails until it has one.
PROMISES: dict[str, Callable[[Results], None]] = {
    "email_domain": _finds_client_by_email_domain,
    "kyc_concept": _finds_utility_bill_by_concept,
    "meaning": _finds_valuation_by_meaning_alone,
    "no_match": _finds_nothing,
}


@pytest.mark.slow
@pytest.mark.parametrize("name", QUERY_EXAMPLES)
async def test_search_example_does_what_its_description_says(
    name: str,
    client: AsyncClient,
    app: FastAPI,
    db_session: AsyncSession,
    real_embedder: Model2VecEmbedder,
) -> None:
    app.state.embedder = real_embedder
    await seed(db_session, real_embedder)

    response = await client.get("/search", params={"q": QUERY_EXAMPLES[name].get("value")})

    assert response.status_code == 200
    PROMISES[name](response.json())
