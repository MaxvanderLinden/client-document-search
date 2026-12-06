from datetime import datetime
from unittest.mock import ANY
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from client_document_search.main import MAX_REQUEST_BODY_BYTES
from client_document_search.schemas import MAX_CONTENT_CHARS
from tests.integration.conftest import MakeClient, MakeDocument

pytestmark = pytest.mark.integration

JOHN = {
    "first_name": "John",
    "last_name": "Doe",
    "email": "John.Doe@NevisWealth.com",
    "description": "Entrepreneur, founder of a Zurich fintech.",
    "social_links": ["https://www.linkedin.com/in/johndoe"],
}
UTILITY_BILL = {"title": "Utility bill", "content": "Electricity bill for March, 12 Main St."}


def assert_utc_timestamp(value: str) -> None:
    assert datetime.fromisoformat(value).utcoffset() is not None


async def test_create_client_returns_201_with_body(client: AsyncClient) -> None:
    response = await client.post("/clients", json=JOHN)

    assert response.status_code == 201
    body = response.json()
    assert body == {**JOHN, "email": "john.doe@neviswealth.com", "id": ANY, "created_at": ANY}
    UUID(body["id"])
    assert_utc_timestamp(body["created_at"])


async def test_create_client_without_optional_fields_defaults_them(client: AsyncClient) -> None:
    response = await client.post(
        "/clients", json={"first_name": "Ana", "last_name": "Silva", "email": "ana@example.com"}
    )

    assert response.status_code == 201
    assert response.json()["description"] is None
    assert response.json()["social_links"] == []


async def test_create_client_with_null_optional_fields_treats_them_as_absent(
    client: AsyncClient,
) -> None:
    # Many HTTP clients send an optional field they have no value for as null.
    response = await client.post(
        "/clients",
        json={
            "first_name": "Ana",
            "last_name": "Silva",
            "email": "ana@example.com",
            "description": None,
            "social_links": None,
        },
    )

    assert response.status_code == 201
    assert response.json()["description"] is None
    assert response.json()["social_links"] == []


async def test_create_client_duplicate_email_any_case_returns_409(
    client: AsyncClient, make_client: MakeClient
) -> None:
    await make_client(email="john.doe@neviswealth.com")

    response = await client.post("/clients", json={**JOHN, "email": "JOHN.DOE@neviswealth.COM"})

    assert response.status_code == 409
    assert response.json() == {"detail": "A client with this email already exists"}


async def test_create_client_after_duplicate_email_still_succeeds(
    client: AsyncClient, make_client: MakeClient
) -> None:
    # The failed insert is rolled back, so the same session keeps working.
    await make_client(email="john.doe@neviswealth.com")
    await client.post("/clients", json=JOHN)

    response = await client.post("/clients", json={**JOHN, "email": "jane.doe@neviswealth.com"})

    assert response.status_code == 201


@pytest.mark.parametrize(
    "payload",
    [
        {"first_name": "John", "last_name": "Doe"},
        {**JOHN, "email": "not-an-email"},
        {**JOHN, "first_name": "  "},
        {**JOHN, "description": "Private\x00banking"},
    ],
    ids=["missing-email", "invalid-email", "blank-first-name", "nul-in-description"],
)
async def test_create_client_invalid_body_returns_422(
    client: AsyncClient, payload: dict[str, object]
) -> None:
    response = await client.post("/clients", json=payload)

    assert response.status_code == 422


async def test_add_document_returns_201_with_body(
    client: AsyncClient, make_client: MakeClient
) -> None:
    owner = await make_client()

    response = await client.post(f"/clients/{owner.id}/documents", json=UTILITY_BILL)

    assert response.status_code == 201
    body = response.json()
    assert body == {**UTILITY_BILL, "client_id": str(owner.id), "id": ANY, "created_at": ANY}
    UUID(body["id"])
    assert_utc_timestamp(body["created_at"])


async def test_add_document_unknown_client_returns_404(client: AsyncClient) -> None:
    response = await client.post(f"/clients/{uuid4()}/documents", json=UTILITY_BILL)

    assert response.status_code == 404
    assert response.json() == {"detail": "Client not found"}


async def test_add_document_malformed_client_id_returns_422(client: AsyncClient) -> None:
    response = await client.post("/clients/not-a-uuid/documents", json=UTILITY_BILL)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "Utility bill"},
        {"title": "Utility bill", "content": "   "},
        {"title": "Utility bill", "content": "x" * (MAX_CONTENT_CHARS + 1)},
        {"title": "Utility bill", "content": "Electricity\x00bill"},
    ],
    ids=["missing-content", "blank-content", "content-over-limit", "nul-in-content"],
)
async def test_add_document_invalid_body_returns_422(
    client: AsyncClient, make_client: MakeClient, payload: dict[str, object]
) -> None:
    owner = await make_client()

    response = await client.post(f"/clients/{owner.id}/documents", json=payload)

    assert response.status_code == 422


async def test_add_document_body_over_size_limit_returns_413(
    client: AsyncClient, make_client: MakeClient
) -> None:
    owner = await make_client()

    response = await client.post(
        f"/clients/{owner.id}/documents",
        json={"title": "Huge", "content": "x" * MAX_REQUEST_BODY_BYTES},
    )

    assert response.status_code == 413


async def test_create_client_location_returns_the_same_client(client: AsyncClient) -> None:
    created = await client.post("/clients", json=JOHN)

    response = await client.get(created.headers["Location"])

    assert created.headers["Location"] == f"/clients/{created.json()['id']}"
    assert response.status_code == 200
    assert response.json() == created.json()


async def test_add_document_location_returns_the_same_document(
    client: AsyncClient, make_client: MakeClient
) -> None:
    owner = await make_client()
    added = await client.post(f"/clients/{owner.id}/documents", json=UTILITY_BILL)

    response = await client.get(added.headers["Location"])

    assert added.headers["Location"] == f"/clients/{owner.id}/documents/{added.json()['id']}"
    assert response.status_code == 200
    assert response.json() == added.json()


async def test_get_client_unknown_id_returns_404(client: AsyncClient) -> None:
    response = await client.get(f"/clients/{uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Client not found"}


@pytest.mark.parametrize("client_exists", [True, False], ids=["unknown-document", "unknown-client"])
async def test_get_document_not_found_returns_404(
    client: AsyncClient, make_client: MakeClient, client_exists: bool
) -> None:
    # An unknown client is the same 404 as an unknown document.
    client_id = (await make_client()).id if client_exists else uuid4()

    response = await client.get(f"/clients/{client_id}/documents/{uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}


async def test_get_document_under_another_client_returns_404(
    client: AsyncClient, make_client: MakeClient, make_document: MakeDocument
) -> None:
    # A document is only reachable under its own client's URL.
    document = await make_document("Utility bill", "Electricity bill for March.")
    other = await make_client(email="someone.else@example.com")

    response = await client.get(f"/clients/{other.id}/documents/{document.id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}


@pytest.mark.parametrize(
    "path",
    [
        "/clients/not-a-uuid",
        "/clients/not-a-uuid/documents/00000000-0000-0000-0000-000000000000",
        "/clients/00000000-0000-0000-0000-000000000000/documents/not-a-uuid",
    ],
    ids=["client", "document-client-id", "document-id"],
)
async def test_get_malformed_id_returns_422(client: AsyncClient, path: str) -> None:
    response = await client.get(path)

    assert response.status_code == 422
