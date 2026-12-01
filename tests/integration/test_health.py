import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.integration


async def test_health_with_database_up_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
