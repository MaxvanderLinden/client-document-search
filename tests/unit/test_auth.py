"""API keys (docs/decisions.md, decision 7). Rejected requests never reach the database,
so they run without one; tests/integration/test_api_keys.py covers accepted ones."""

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from client_document_search.auth import hash_api_key, is_known_key
from client_document_search.config import Settings

KEY = "reviewer-key"
OTHER_KEY = "former-reviewer-key"
KEY_HASHES = {"reviewer": hash_api_key(KEY), "former": hash_api_key(OTHER_KEY)}


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(database_url=database_url, api_key_hashes=KEY_HASHES)


def test_is_known_key_with_any_holders_key_returns_true() -> None:
    assert is_known_key(KEY, KEY_HASHES)
    assert is_known_key(OTHER_KEY, KEY_HASHES)


def test_is_known_key_with_unknown_key_returns_false() -> None:
    assert not is_known_key("guess", KEY_HASHES)
    assert not is_known_key(KEY, {})


async def test_search_without_key_returns_401_with_bearer_challenge(client: AsyncClient) -> None:
    response = await client.get("/search", params={"q": "NevisWealth"})

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Missing or unknown API key"}


@pytest.mark.parametrize(
    "authorization",
    [f"Bearer {KEY}x", f"Bearer {hash_api_key(KEY)}", f"Basic {KEY}", KEY],
    ids=["wrong-key", "the-stored-hash", "basic-scheme", "no-scheme"],
)
async def test_search_with_invalid_credentials_returns_401(
    client: AsyncClient, authorization: str
) -> None:
    response = await client.get(
        "/search", params={"q": "NevisWealth"}, headers={"Authorization": authorization}
    )

    assert response.status_code == 401


async def test_create_client_without_key_returns_401(client: AsyncClient) -> None:
    response = await client.post(
        "/clients", json={"first_name": "Emma", "last_name": "Keller", "email": "e@example.com"}
    )

    assert response.status_code == 401


async def test_summary_without_key_returns_401(client: AsyncClient) -> None:
    client_id = document_id = "00000000-0000-0000-0000-000000000000"

    response = await client.get(f"/clients/{client_id}/documents/{document_id}/summary")

    assert response.status_code == 401


@pytest.mark.parametrize("path", ["/docs", "/openapi.json"])
async def test_docs_without_key_are_served(client: AsyncClient, path: str) -> None:
    response = await client.get(path)

    assert response.status_code == 200


async def test_openapi_documents_bearer_scheme_and_401(client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()

    assert spec["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
    assert "401" in spec["paths"]["/search"]["get"]["responses"]
    assert "security" not in spec["paths"]["/health"]["get"]


def test_settings_requiring_keys_without_any_are_rejected() -> None:
    with pytest.raises(ValidationError, match="REQUIRE_API_KEYS"):
        Settings(require_api_keys=True, api_key_hashes={})


def test_settings_with_malformed_hash_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(api_key_hashes={"reviewer": "not-a-sha256"})


def test_settings_read_key_hashes_from_environment_as_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("API_KEY_HASHES", f'{{"reviewer": "{hash_api_key(KEY)}"}}')
    monkeypatch.setenv("REQUIRE_API_KEYS", "true")

    settings = Settings()

    assert settings.api_key_hashes == {"reviewer": hash_api_key(KEY)}
