import pytest
from httpx import AsyncClient

from client_document_search.schemas import MAX_QUERY_CHARS

pytestmark = pytest.mark.integration


async def test_search_missing_query_returns_422(client: AsyncClient) -> None:
    response = await client.get("/search")

    assert response.status_code == 422


@pytest.mark.parametrize(
    "q",
    ["", "   ", "\t\n", "x" * (MAX_QUERY_CHARS + 1), "a\x00b"],
    ids=["empty", "spaces", "tab-newline", "over-limit", "nul-character"],
)
async def test_search_invalid_query_returns_422(client: AsyncClient, q: str) -> None:
    response = await client.get("/search", params={"q": q})

    assert response.status_code == 422


async def test_search_query_at_limit_is_accepted(client: AsyncClient) -> None:
    response = await client.get("/search", params={"q": "x" * MAX_QUERY_CHARS})

    assert response.status_code == 200


async def test_search_no_data_returns_empty_list(client: AsyncClient) -> None:
    response = await client.get("/search", params={"q": "NevisWealth"})

    assert response.status_code == 200
    assert response.json() == []


async def test_search_openapi_documents_both_result_shapes(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")

    items = response.json()["paths"]["/search"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["items"]
    assert items["discriminator"]["propertyName"] == "type"
    assert sorted(items["discriminator"]["mapping"]) == ["client", "document"]


async def test_search_openapi_offers_the_readme_queries(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")

    [q] = response.json()["paths"]["/search"]["get"]["parameters"]
    values = [example["value"] for example in q["examples"].values()]
    assert values == ["NevisWealth", "address proof", "home appraisal", "pizza"]
