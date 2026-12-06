"""Client matching and ranking, per decision 1 in docs/decisions.md."""

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search.services.client_search import client_search_statement, find_clients
from client_document_search.services.search import MAX_CLIENT_RESULTS
from tests.integration.conftest import MakeClient

pytestmark = pytest.mark.integration


async def search_clients(client: AsyncClient, q: str) -> list[dict[str, Any]]:
    response = await client.get("/search", params={"q": q})
    assert response.status_code == 200
    return [item for item in response.json() if item["type"] == "client"]


def emails(results: list[dict[str, Any]]) -> list[str]:
    return [result["client"]["email"] for result in results]


async def test_search_by_email_domain_finds_client(
    client: AsyncClient, make_client: MakeClient
) -> None:
    await make_client(email="john.doe@neviswealth.com")
    await make_client(email="jane.roe@example.com")

    results = await search_clients(client, "NevisWealth")

    assert emails(results) == ["john.doe@neviswealth.com"]
    assert results[0]["matched_on"] == ["email"]


@pytest.mark.parametrize(
    "q",
    ["Nevis Wealth", "John Doe", "doe john", "JOHN neviswealth"],
    ids=["words-in-email", "full-name", "reversed-name", "name-and-domain"],
)
async def test_search_matches_every_word_in_any_order(
    client: AsyncClient, make_client: MakeClient, q: str
) -> None:
    await make_client(first_name="John", last_name="Doe", email="john.doe@neviswealth.com")
    await make_client(first_name="Jane", last_name="Roe", email="jane.roe@example.com")

    results = await search_clients(client, q)

    assert emails(results) == ["john.doe@neviswealth.com"]


@pytest.mark.parametrize("q", ["muller", "MÜLLER", "Müller"])
async def test_search_ignores_case_and_accents(
    client: AsyncClient, make_client: MakeClient, q: str
) -> None:
    await make_client(first_name="Anna", last_name="Müller", email="anna@example.ch")

    results = await search_clients(client, q)

    assert emails(results) == ["anna@example.ch"]
    assert results[0]["matched_on"] == ["last_name"]


async def test_search_by_description_word_finds_client(
    client: AsyncClient, make_client: MakeClient
) -> None:
    await make_client(email="ana@example.com", description="Founder of a Zurich fintech")

    results = await search_clients(client, "zurich")

    assert emails(results) == ["ana@example.com"]
    assert results[0]["matched_on"] == ["description"]


@pytest.mark.parametrize(
    ("q", "matched_on"),
    [
        ("neviswelth", ["email"]),
        # "doe" also appears in the last name and email as a word match.
        ("jon doe", ["first_name", "last_name", "email"]),
    ],
    ids=["typo-in-domain", "typo-in-first-name"],
)
async def test_search_with_typo_finds_client(
    client: AsyncClient, make_client: MakeClient, q: str, matched_on: list[str]
) -> None:
    await make_client(first_name="John", last_name="Doe", email="john.doe@neviswealth.com")

    results = await search_clients(client, q)

    assert emails(results) == ["john.doe@neviswealth.com"]
    assert results[0]["matched_on"] == matched_on


@pytest.mark.parametrize("q", ["pizza", "joan", "john smith"])
async def test_search_unrelated_or_near_miss_query_finds_no_client(
    client: AsyncClient, make_client: MakeClient, q: str
) -> None:
    await make_client(first_name="John", last_name="Doe", email="john.doe@neviswealth.com")

    assert await search_clients(client, q) == []


# Words of 3 or more characters reach the `LIKE`; the shorter ones only the typo match.
# `unaccent` turns the full-width forms (U+FF05, U+FF3F) into `%` and `_`.
@pytest.mark.parametrize(
    "q",
    [
        "%",
        "_",
        "%%",
        "\\",
        "'",
        "%%%",
        "___",
        "j_hn",
        "\uff05\uff05\uff05",
        "\uff3f\uff3f\uff3f",
        "j\uff3fhn",
    ],
)
async def test_search_special_characters_match_literally(
    client: AsyncClient, make_client: MakeClient, q: str
) -> None:
    await make_client(email="john.doe@neviswealth.com")
    await make_client(email="jane.roe@example.com")

    assert await search_clients(client, q) == []


@pytest.mark.parametrize("q", ["100%", "100\uff05"], ids=["ascii", "full-width"])
async def test_search_percent_sign_in_a_word_matches_only_itself(
    client: AsyncClient, make_client: MakeClient, q: str
) -> None:
    await make_client(email="owner@example.com", description="Owns 100% of the family firm")
    await make_client(email="other@example.com", description="Account number 10045")

    assert emails(await search_clients(client, q)) == ["owner@example.com"]


async def test_search_ranks_exact_then_name_then_description_then_typo(
    client: AsyncClient, make_client: MakeClient
) -> None:
    await make_client(first_name="Johnny", last_name="Doerr", email="jd@example.com")
    await make_client(
        first_name="Ann", last_name="Lee", email="ann@example.com", description="Ex-John Doe Ltd"
    )
    await make_client(first_name="Jon", last_name="Doe", email="jon@example.com")
    await make_client(first_name="John", last_name="Doe", email="john@example.com")

    results = await search_clients(client, "john doe")

    assert emails(results) == [
        "john@example.com",  # 1. exact full name
        "jd@example.com",  # 2. both words inside the name
        "ann@example.com",  # 3. both words only in the description
        "jon@example.com",  # 4. typo match
    ]


async def test_search_ties_are_ordered_by_name(
    client: AsyncClient, make_client: MakeClient
) -> None:
    await make_client(first_name="Zoe", last_name="Smith", email="zoe@neviswealth.com")
    await make_client(first_name="Adam", last_name="Smith", email="adam@neviswealth.com")
    await make_client(first_name="Bea", last_name="Jones", email="bea@neviswealth.com")

    results = await search_clients(client, "neviswealth")

    assert emails(results) == [
        "bea@neviswealth.com",
        "adam@neviswealth.com",
        "zoe@neviswealth.com",
    ]


async def test_search_returns_at_most_the_client_cap(
    client: AsyncClient, make_client: MakeClient
) -> None:
    for i in range(MAX_CLIENT_RESULTS + 2):
        await make_client(email=f"advisor{i}@neviswealth.com")

    results = await search_clients(client, "neviswealth")

    assert len(results) == MAX_CLIENT_RESULTS


@pytest.mark.parametrize("q", ["neviswelth", "john neviswealth"], ids=["one-word", "two-words"])
async def test_client_search_query_never_scans_every_client(
    db_session: AsyncSession, q: str
) -> None:
    # With sequential scans priced out, the plan still has one only if some branch
    # of the WHERE clause can't use an index.
    connection = await db_session.connection()
    # Compiled with bound parameters, as the app sends it.
    compiled = client_search_statement(q, limit=MAX_CLIENT_RESULTS).compile(
        dialect=connection.dialect
    )
    await connection.exec_driver_sql("SET LOCAL enable_seqscan = off")

    result = await connection.exec_driver_sql(f"EXPLAIN {compiled}", compiled.params)
    plan = "\n".join(result.scalars())

    assert "Seq Scan on clients" not in plan, plan


@pytest.mark.parametrize(
    ("q", "names_a_client"),
    [
        ("john doe", True),  # tier 1: exact full name
        ("john.doe@neviswealth.com", True),  # tier 1: exact email
        ("doe", True),  # tier 2: a word of the name
        ("neviswealth", True),  # tier 2: a word of the email
        ("acme", False),  # tier 3: description only
        ("jon doe", False),  # tier 4: typo only
        ("pizza", False),
    ],
)
async def test_find_clients_reports_whether_the_query_names_a_client(
    db_session: AsyncSession, make_client: MakeClient, q: str, names_a_client: bool
) -> None:
    await make_client(
        first_name="John",
        last_name="Doe",
        email="john.doe@neviswealth.com",
        description="Former director at Acme",
    )

    matches = await find_clients(db_session, q, limit=MAX_CLIENT_RESULTS, fuzzy_threshold=0.5)

    assert matches.names_a_client is names_a_client


async def test_search_short_word_is_not_a_substring_match(
    client: AsyncClient, make_client: MakeClient
) -> None:
    # `a` is inside "marley" and "example", so as a substring it matched every client.
    # Only the typo match is left, which needs a word that starts like the query.
    await make_client(first_name="Anna", last_name="Mueller", email="anna@example.ch")
    await make_client(first_name="Bob", last_name="Marley", email="bob@marley.com")

    results = await search_clients(client, "a")

    assert emails(results) == ["anna@example.ch"]


@pytest.mark.parametrize("q", ["li", "%", "_", "x y"])
async def test_search_short_words_with_no_close_word_find_no_client(
    client: AsyncClient, make_client: MakeClient, q: str
) -> None:
    await make_client(first_name="Anna", last_name="Mueller", email="anna@example.ch")
    await make_client(first_name="Bob", last_name="Marley", email="bob@marley.com")

    assert await search_clients(client, q) == []


async def test_search_ignores_short_words_next_to_a_longer_one(
    client: AsyncClient, make_client: MakeClient
) -> None:
    await make_client(first_name="Anna", last_name="Mueller", email="anna@example.ch")
    await make_client(first_name="Bob", last_name="Marley", email="bob@marley.com")

    # Anna has an `a` but no "marley": only the longer word decides who matches.
    results = await search_clients(client, "a marley")

    assert emails(results) == ["bob@marley.com"]


async def test_search_two_letter_surname_is_found_with_a_first_name(
    client: AsyncClient, make_client: MakeClient
) -> None:
    await make_client(first_name="Wei", last_name="Li", email="wei.li@example.com")
    await make_client(first_name="Emma", last_name="Keller", email="emma@example.com")

    results = await search_clients(client, "wei li")

    assert emails(results) == ["wei.li@example.com"]
