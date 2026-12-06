from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient

from client_document_search.schemas import MAX_QUERY_CHARS
from tests.integration.conftest import MakeClient, MakeDocument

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

    parameters = response.json()["paths"]["/search"]["get"]["parameters"]
    [q] = [p for p in parameters if p["name"] == "q"]
    values = [example["value"] for example in q["examples"].values()]
    assert values == ["NevisWealth", "address proof", "home appraisal", "pizza"]


def _ids(results: list[dict[str, Any]], kind: str) -> list[str]:
    return [r[kind]["id"] for r in results if r["type"] == kind]


async def test_search_with_client_id_finds_only_that_clients_documents(
    client: AsyncClient, make_client: MakeClient, make_document: MakeDocument
) -> None:
    emma, john = await make_client(first_name="Emma"), await make_client()
    emmas_bill = await make_document("Utility bill", "Water bill, Rheinweg 8.", client_id=emma.id)
    await make_document("Utility bill", "Electricity bill, Seestrasse 12.", client_id=john.id)

    response = await client.get("/search", params={"q": "address proof", "client_id": str(emma.id)})

    assert response.status_code == 200
    assert _ids(response.json(), "document") == [str(emmas_bill.id)]


async def test_search_with_client_id_finds_only_that_client(
    client: AsyncClient, make_client: MakeClient
) -> None:
    john = await make_client(email="john.doe@neviswealth.com")
    await make_client(email="jane.doe@neviswealth.com")

    response = await client.get("/search", params={"q": "NevisWealth", "client_id": str(john.id)})

    assert response.status_code == 200
    assert _ids(response.json(), "client") == [str(john.id)]


async def test_search_with_client_id_and_no_match_returns_empty_list(
    client: AsyncClient, make_client: MakeClient, make_document: MakeDocument
) -> None:
    emma = await make_client(first_name="Emma")
    await make_document("Utility bill", "Electricity bill, Seestrasse 12.")

    response = await client.get("/search", params={"q": "address proof", "client_id": str(emma.id)})

    assert response.status_code == 200
    assert response.json() == []


async def test_search_with_unknown_client_id_returns_404(client: AsyncClient) -> None:
    response = await client.get("/search", params={"q": "address proof", "client_id": str(uuid4())})

    assert response.status_code == 404
    assert response.json() == {"detail": "Client not found"}


async def test_search_with_malformed_client_id_returns_422(client: AsyncClient) -> None:
    response = await client.get("/search", params={"q": "address proof", "client_id": "emma"})

    assert response.status_code == 422
