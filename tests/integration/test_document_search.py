"""Document matching and ranking, per decisions 2 and 4 in docs/decisions.md.

Embeddings come from `FakeEmbedder`: texts are close in meaning only when they
share a word or one of its listed synonyms.
"""

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search import schemas
from client_document_search.services import clients
from client_document_search.services.document_search import rank_documents
from client_document_search.services.search import MAX_DOCUMENT_RESULTS
from tests.fakes import FakeEmbedder
from tests.integration.conftest import MakeClient, MakeDocument

pytestmark = pytest.mark.integration

UTILITY_BILL = {
    "title": "EWZ invoice March 2026",
    "content": "Utility bill for electricity at Seestrasse 1, Zurich. Amount due: CHF 84.",
}
PASSPORT = {"title": "Passport scan", "content": "Swiss passport, valid until 2031."}


async def search_documents(client: AsyncClient, q: str) -> list[dict[str, Any]]:
    response = await client.get("/search", params={"q": q})
    assert response.status_code == 200
    return [item for item in response.json() if item["type"] == "document"]


def titles(results: list[dict[str, Any]]) -> list[str]:
    return [result["document"]["title"] for result in results]


async def test_search_address_proof_finds_utility_bill_document(
    client: AsyncClient, make_document: MakeDocument
) -> None:
    await make_document(**UTILITY_BILL)
    await make_document(**PASSPORT)

    results = await search_documents(client, "address proof")

    assert titles(results) == [UTILITY_BILL["title"]]
    assert results[0]["matched_on"] == ["content"]
    assert results[0]["expanded_from"] == ["proof of address"]
    assert "**Utility** **bill**" in results[0]["snippet"]


async def test_search_document_result_has_the_full_document_and_its_client(
    client: AsyncClient, make_client: MakeClient, make_document: MakeDocument
) -> None:
    owner = await make_client(first_name="Anna", last_name="Müller")
    document = await make_document(**PASSPORT, client_id=owner.id)

    [result] = await search_documents(client, "passport")

    assert result["document"] == schemas.Document.model_dump(document, mode="json")
    assert result["client"] == {"id": str(owner.id), "first_name": "Anna", "last_name": "Müller"}


async def test_search_matches_word_forms(client: AsyncClient, make_document: MakeDocument) -> None:
    await make_document(title="Bank statement Q1", content="Account balance on 31 March.")

    results = await search_documents(client, "statements")

    assert titles(results) == ["Bank statement Q1"]
    assert results[0]["matched_on"] == ["title"]


@pytest.mark.parametrize(
    ("q", "title", "content"),
    [
        ("muller", "Sale of Müller Payments AG", "Share purchase agreement."),
        ("Zürich", "Bank statement", "Sent to Bahnhofstrasse 5, Zurich."),
    ],
    ids=["plain-query-accented-text", "accented-query-plain-text"],
)
async def test_search_ignores_accents(
    client: AsyncClient, make_document: MakeDocument, q: str, title: str, content: str
) -> None:
    await make_document(title=title, content=content)

    [result] = await search_documents(client, q)

    assert {"title", "content"} & set(result["matched_on"])


async def test_search_query_words_can_be_split_over_title_and_content(
    client: AsyncClient, make_document: MakeDocument
) -> None:
    await make_document(**UTILITY_BILL)

    [result] = await search_documents(client, "electricity invoice")

    assert result["matched_on"][:2] == ["title", "content"]
    assert "**electricity**" in result["snippet"]


async def test_search_finds_document_by_meaning_alone(
    client: AsyncClient, make_document: MakeDocument
) -> None:
    content = "Valuation of the family property on Lake Geneva, prepared by an assessor."
    await make_document(title="Valuation report", content=content)

    results = await search_documents(client, "home")

    assert titles(results) == ["Valuation report"]
    assert results[0]["matched_on"] == ["meaning"]
    assert results[0]["expanded_from"] == []
    # No word matched, so the snippet is the start of the content, unmarked.
    assert results[0]["snippet"].startswith("Valuation of the family property")
    assert "**" not in results[0]["snippet"]


async def test_search_ranks_query_words_above_concept_matches(
    client: AsyncClient, make_document: MakeDocument
) -> None:
    await make_document(**UTILITY_BILL)
    await make_document(title="Proof of address", content="Letter from the commune of Zug.")

    results = await search_documents(client, "proof of address")

    assert titles(results) == ["Proof of address", UTILITY_BILL["title"]]
    assert results[0]["matched_on"] == ["title", "meaning"]


async def test_search_snippet_shows_the_match_in_a_long_document(
    client: AsyncClient, make_document: MakeDocument
) -> None:
    filler = "The portfolio was rebalanced after the quarterly review. " * 200
    await make_document(
        title="Annual review", content=f"{filler}Copy of passport attached. {filler}"
    )

    [result] = await search_documents(client, "passport")

    assert "**passport**" in result["snippet"]
    assert len(result["snippet"]) < 600


@pytest.mark.parametrize("q", ["pizza", "dentist appointment"])
async def test_search_unrelated_query_finds_no_document(
    client: AsyncClient, make_document: MakeDocument, q: str
) -> None:
    await make_document(**UTILITY_BILL)
    await make_document(**PASSPORT)

    assert await search_documents(client, q) == []


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("-pizza", []),
        ("-passport", [PASSPORT["title"]]),
        ("passport or pizza", []),
    ],
    ids=["minus-does-not-negate", "minus-is-ignored", "or-does-not-widen"],
)
async def test_search_by_words_reads_no_operators_in_the_query(
    db_session: AsyncSession, make_document: MakeDocument, q: str, expected: list[str]
) -> None:
    passport = await make_document(**PASSPORT)
    bill = await make_document(**UTILITY_BILL)
    titles_by_id = {document.id: document.title for document in (passport, bill)}

    ranking = await rank_documents(
        db_session, q, embedder=FakeEmbedder(), similarity_threshold=0.25, by_meaning=False
    )

    assert [titles_by_id[document_id] for document_id in ranking.ids] == expected


async def test_search_ignores_embeddings_from_another_model(
    client: AsyncClient, db_session: AsyncSession, make_client: MakeClient
) -> None:
    class OldModel(FakeEmbedder):
        model_name = "old-model"

    owner = await make_client()
    data = schemas.DocumentCreate(title="Valuation report", content="Family property in Geneva.")
    await clients.add_document(db_session, owner.id, data, OldModel())

    assert await search_documents(client, "home") == []


async def test_search_returns_at_most_the_document_cap(
    client: AsyncClient, make_client: MakeClient, make_document: MakeDocument
) -> None:
    owner = await make_client()
    for i in range(MAX_DOCUMENT_RESULTS + 2):
        await make_document(title=f"Passport copy {i}", content="Passport.", client_id=owner.id)

    results = await search_documents(client, "passport")

    assert len(results) == MAX_DOCUMENT_RESULTS


async def test_rank_documents_can_switch_off_each_ranking(
    db_session: AsyncSession, make_document: MakeDocument
) -> None:
    # Used by evaluation/ to measure what each part of search adds.
    bill = await make_document(**UTILITY_BILL)
    valuation = await make_document(
        title="Valuation report", content="Valuation of the family property on Lake Geneva."
    )

    async def ranked(
        query: str, *, by_words: bool = True, expand_concepts: bool = True, by_meaning: bool = True
    ) -> list[object]:
        ranking = await rank_documents(
            db_session,
            query,
            embedder=FakeEmbedder(),
            similarity_threshold=0.25,
            by_words=by_words,
            expand_concepts=expand_concepts,
            by_meaning=by_meaning,
        )
        return list(ranking.ids)

    assert await ranked("address proof") == [bill.id]
    assert await ranked("address proof", expand_concepts=False) == []
    assert await ranked("address proof", by_words=False) == []
    assert await ranked("home") == [valuation.id]
    assert await ranked("home", by_meaning=False) == []
