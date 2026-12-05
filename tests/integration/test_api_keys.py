"""Requests with a valid API key (docs/decisions.md, decision 7). Rejected ones are
in tests/unit/test_auth.py."""

import pytest
from httpx import AsyncClient

from client_document_search.auth import hash_api_key
from client_document_search.config import Settings

pytestmark = pytest.mark.integration

KEY = "reviewer-key"


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url,
        api_key_hashes={"reviewer": hash_api_key(KEY)},
        require_api_keys=True,
    )


async def test_create_client_and_search_with_key_succeed(client: AsyncClient) -> None:
    headers = {"Authorization": f"Bearer {KEY}"}

    created = await client.post(
        "/clients",
        json={"first_name": "John", "last_name": "Doe", "email": "john.doe@neviswealth.com"},
        headers=headers,
    )
    found = await client.get("/search", params={"q": "NevisWealth"}, headers=headers)

    assert created.status_code == 201
    assert found.status_code == 200
    assert [item["client"]["id"] for item in found.json()] == [created.json()["id"]]


async def test_health_without_key_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
