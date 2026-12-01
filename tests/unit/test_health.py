from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.exc import OperationalError

from client_document_search.db import get_session


class UnreachableSession:
    async def execute(self, *_args: object) -> None:
        raise OperationalError("SELECT 1", None, ConnectionRefusedError("connection refused"))


async def test_health_with_database_unreachable_returns_503(
    app: FastAPI, client: AsyncClient
) -> None:
    app.dependency_overrides[get_session] = UnreachableSession

    response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
