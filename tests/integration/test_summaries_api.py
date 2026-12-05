from datetime import datetime
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search import models
from client_document_search.summaries import get_summariser
from tests.fakes import FakeSummariser
from tests.integration.conftest import MakeClient, MakeDocument

pytestmark = pytest.mark.integration

BILL_TITLE = "Limmat Energie invoice"
BILL_CONTENT = "Utility bill for Seestrasse 12, Zurich. Amount due: CHF 84.20."


def use_summariser(app: FastAPI, summariser: FakeSummariser | None) -> None:
    app.dependency_overrides[get_summariser] = lambda: summariser


def summary_url(client_id: UUID, document_id: UUID) -> str:
    return f"/clients/{client_id}/documents/{document_id}/summary"


async def stored_summaries(db_session: AsyncSession) -> int:
    return await db_session.scalar(select(func.count()).select_from(models.DocumentSummary)) or 0


async def test_get_summary_first_request_generates_facts(
    client: AsyncClient, app: FastAPI, make_document: MakeDocument
) -> None:
    summariser = FakeSummariser()
    use_summariser(app, summariser)
    document = await make_document(BILL_TITLE, BILL_CONTENT)

    response = await client.get(summary_url(document.client_id, document.id))

    assert response.status_code == 200
    body = response.json()
    assert body["document_id"] == str(document.id)
    assert body["facts"]["document_type"] == "limmat energie invoice"
    assert body["facts"]["description"] == "Utility bill for Seestrasse 12, Zurich"
    assert body["generated_by"] == "fake-summariser"
    assert datetime.fromisoformat(body["created_at"]).utcoffset() is not None
    assert summariser.calls == 1


async def test_get_summary_again_returns_stored_copy_without_calling_model(
    client: AsyncClient, app: FastAPI, make_document: MakeDocument
) -> None:
    summariser = FakeSummariser()
    use_summariser(app, summariser)
    document = await make_document(BILL_TITLE, BILL_CONTENT)
    first = await client.get(summary_url(document.client_id, document.id))

    second = await client.get(summary_url(document.client_id, document.id))

    assert second.status_code == 200
    assert second.json() == first.json()
    assert summariser.calls == 1


async def test_get_summary_stored_copy_is_served_without_model(
    client: AsyncClient, app: FastAPI, make_document: MakeDocument
) -> None:
    document = await make_document(BILL_TITLE, BILL_CONTENT)
    use_summariser(app, FakeSummariser())
    await client.get(summary_url(document.client_id, document.id))
    use_summariser(app, None)

    response = await client.get(summary_url(document.client_id, document.id))

    assert response.status_code == 200
    assert response.json()["generated_by"] == "fake-summariser"


async def test_get_summary_without_model_returns_503_and_stores_nothing(
    client: AsyncClient, app: FastAPI, make_document: MakeDocument, db_session: AsyncSession
) -> None:
    use_summariser(app, None)
    document = await make_document(BILL_TITLE, BILL_CONTENT)

    response = await client.get(summary_url(document.client_id, document.id))

    assert response.status_code == 503
    assert response.json() == {"detail": "Summaries are not configured: set ANTHROPIC_API_KEY"}
    assert await stored_summaries(db_session) == 0


async def test_get_summary_model_failure_returns_503_and_later_request_retries(
    client: AsyncClient, app: FastAPI, make_document: MakeDocument, db_session: AsyncSession
) -> None:
    document = await make_document(BILL_TITLE, BILL_CONTENT)
    use_summariser(app, FakeSummariser(fail=True))

    failed = await client.get(summary_url(document.client_id, document.id))

    assert failed.status_code == 503
    assert failed.json() == {"detail": "The summary model failed; try again later"}
    assert await stored_summaries(db_session) == 0

    use_summariser(app, FakeSummariser())
    retried = await client.get(summary_url(document.client_id, document.id))
    assert retried.status_code == 200


async def test_get_summary_unknown_document_returns_404(
    client: AsyncClient, app: FastAPI, make_client: MakeClient
) -> None:
    summariser = FakeSummariser()
    use_summariser(app, summariser)
    owner = await make_client()

    response = await client.get(summary_url(owner.id, uuid4()))

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}
    assert summariser.calls == 0


async def test_get_summary_unknown_document_without_model_returns_404(
    client: AsyncClient, app: FastAPI, make_client: MakeClient
) -> None:
    # Not 503: no key would make this request succeed, so the id is the problem to report.
    use_summariser(app, None)
    owner = await make_client()

    response = await client.get(summary_url(owner.id, uuid4()))

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}


async def test_get_summary_of_another_clients_document_returns_404(
    client: AsyncClient, app: FastAPI, make_client: MakeClient, make_document: MakeDocument
) -> None:
    use_summariser(app, FakeSummariser())
    document = await make_document(BILL_TITLE, BILL_CONTENT)
    someone_else = await make_client()

    response = await client.get(summary_url(someone_else.id, document.id))

    assert response.status_code == 404


async def test_get_summary_invalid_document_id_returns_422(client: AsyncClient) -> None:
    response = await client.get(f"/clients/{uuid4()}/documents/not-a-uuid/summary")

    assert response.status_code == 422


async def test_deleting_document_deletes_its_summary(
    client: AsyncClient, app: FastAPI, make_document: MakeDocument, db_session: AsyncSession
) -> None:
    use_summariser(app, FakeSummariser())
    document = await make_document(BILL_TITLE, BILL_CONTENT)
    await client.get(summary_url(document.client_id, document.id))

    await db_session.delete(await db_session.get_one(models.Document, document.id))
    await db_session.flush()

    assert await stored_summaries(db_session) == 0
