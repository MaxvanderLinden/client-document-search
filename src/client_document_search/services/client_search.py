"""Client matching and ranking (docs/decisions.md, decision 1).

Both the query and the fields are compared after `search_normalise`
(lower-case, accents removed), so "MÜLLER" finds "Müller". A client matches when:

- every query word appears in its first name, last name, email or description, or
- the whole query closely matches its full name or email (a typo match, by trigram
  `word_similarity`).

Every branch of that OR is indexable (`LIKE` and `<%` on trigram indexes), so a
search reads only candidate clients instead of scanning them all.

Results are ranked in tiers, best first:

1. the query is exactly the client's email or full name
2. every word appears in the name or email
3. every word appears somewhere, but at least one only in the description
4. typo matches only

Within a tier, the closer trigram match comes first, then last name, first name
and id, so the order is always the same.

A match in tiers 1 or 2 means the query names a client. Document search uses that
to skip the language model's query expansion (docs/decisions.md, decision 9).
"""

from dataclasses import dataclass
from typing import Any, get_args
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, case, false, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from client_document_search import models, schemas

# Each word adds a LIKE per field, so this bounds the size of the SQL. Words after
# this are ignored: ten words is far more than a client lookup needs.
MAX_QUERY_WORDS = 10
# A trigram index can't serve a pattern under 3 characters, and such a word is in nearly
# every client (`a`, `e`), so it narrows nothing. Shorter words are left out of the
# substring match; the typo match still sees them (decision 1).
MIN_SUBSTRING_WORD_CHARS = 3
LIKE_ESCAPE = "\\"
# `a <% b` is `word_similarity(a, b) >= this setting`. Set per transaction from
# `client_fuzzy_threshold`, so the typo match can use the trigram indexes.
WORD_SIMILARITY_THRESHOLD_SETTING = "pg_trgm.word_similarity_threshold"
# The order of the match flags in each row of `client_search_statement`.
CLIENT_FIELDS: tuple[schemas.ClientField, ...] = get_args(schemas.ClientField)
# Tiers up to this one (exact, or every word in the name or email) mean the query
# names a client. Tier 3 (description) and 4 (typo) are too weak to say so.
NAMING_TIER = 2


@dataclass(frozen=True)
class ClientMatches:
    results: list[schemas.ClientResult]
    # Some client matched in tier 1 or 2: the query is about a person.
    names_a_client: bool


def _normalised(
    expression: ColumnElement[str] | InstrumentedAttribute[str] | InstrumentedAttribute[str | None],
) -> ColumnElement[str]:
    return func.search_normalise(expression)


def _contains_pattern(word: str) -> ColumnElement[str]:
    """`%word%` in SQL, with LIKE's wildcards escaped so `%` and `_` match literally.

    Escaped after normalising, not before: `unaccent` turns look-alikes such as the
    full-width percent sign and low line into `%` and `_`.
    """
    escaped = _normalised(literal(word))
    for char in (LIKE_ESCAPE, "%", "_"):  # The escape character first.
        escaped = func.replace(escaped, char, LIKE_ESCAPE + char)
    return literal("%").concat(escaped).concat("%")


async def find_clients(
    session: AsyncSession,
    query: str,
    *,
    limit: int,
    fuzzy_threshold: float,
    client_id: UUID | None = None,
) -> ClientMatches:
    # Transaction-local (`true`), so it never leaks to other requests on a pooled
    # connection. A bound value: unlike SET, set_config takes parameters.
    await session.execute(
        select(func.set_config(WORD_SIMILARITY_THRESHOLD_SETTING, str(fuzzy_threshold), True))
    )
    statement = client_search_statement(query, limit=limit)
    if client_id is not None:
        # Then the result is that client or nothing: search within one client's book.
        statement = statement.where(models.Client.id == client_id)
    rows = (await session.execute(statement)).all()
    results: list[schemas.ClientResult] = []
    for client, *flags, _tier in rows:
        results.append(
            schemas.ClientResult(
                client=schemas.Client.model_validate(client),
                # A NULL description makes its flag NULL, which counts as no match.
                matched_on=[name for name, flag in zip(CLIENT_FIELDS, flags, strict=True) if flag],
            )
        )
    # Rows are best tier first, so a naming match, if any, is among those returned.
    return ClientMatches(
        results=results, names_a_client=any(row.tier <= NAMING_TIER for row in rows)
    )


def client_search_statement(query: str, *, limit: int) -> Select[*tuple[Any, ...]]:
    """The client row, one match flag per field in `CLIENT_FIELDS` order, then its tier.

    Typo matches compare against `pg_trgm.word_similarity_threshold`, which
    `find_clients` sets first.
    """
    words = query.split()[:MAX_QUERY_WORDS]
    phrase = _normalised(literal(" ".join(words)))
    patterns = [_contains_pattern(word) for word in words if len(word) >= MIN_SUBSTRING_WORD_CHARS]

    fields: dict[schemas.ClientField, ColumnElement[str]] = {
        "first_name": _normalised(models.Client.first_name),
        "last_name": _normalised(models.Client.last_name),
        "email": _normalised(models.Client.email),
        "description": _normalised(models.Client.description),
    }
    full_name = _normalised(models.client_full_name())

    def contains_any_word(field: schemas.ClientField) -> ColumnElement[bool]:
        if not patterns:
            return false()
        return or_(*(fields[field].like(p, escape=LIKE_ESCAPE) for p in patterns))

    def every_word_in(*names: schemas.ClientField) -> ColumnElement[bool]:
        if not patterns:  # An empty `and_` is true: a query of short words matches nothing.
            return false()
        return and_(
            *(or_(*(fields[name].like(p, escape=LIKE_ESCAPE) for name in names)) for p in patterns)
        )

    # `<%` rather than `word_similarity() >=`: only the operator can use an index.
    name_is_close = phrase.bool_op("<%")(full_name)
    email_is_close = phrase.bool_op("<%")(fields["email"])

    in_name_or_email = every_word_in("first_name", "last_name", "email")
    in_any_field = every_word_in("first_name", "last_name", "email", "description")
    tier = case(
        (or_(fields["email"] == phrase, full_name == phrase), 1),
        (in_name_or_email, 2),
        (in_any_field, 3),
        else_=4,
    )
    # A typo match only counts towards `matched_on` when no word match explains the
    # client; otherwise a close full name would flag the first name for "muller".
    # IS NOT TRUE, not NOT: a NULL description makes the word match NULL, not false.
    no_word_match = in_any_field.is_not(True)
    typo_on_name = and_(no_word_match, name_is_close)
    typo_on_email = and_(no_word_match, email_is_close)
    matched: dict[schemas.ClientField, ColumnElement[bool]] = {
        "first_name": or_(contains_any_word("first_name"), typo_on_name),
        "last_name": or_(contains_any_word("last_name"), typo_on_name),
        "email": or_(contains_any_word("email"), typo_on_email),
        "description": contains_any_word("description"),
    }

    closeness = func.greatest(
        func.word_similarity(phrase, full_name), func.word_similarity(phrase, fields["email"])
    )
    return (
        select(
            models.Client,
            *(matched[name].label(name) for name in CLIENT_FIELDS),
            tier.label("tier"),
        )
        .where(or_(in_any_field, name_is_close, email_is_close))
        .order_by(
            tier,
            closeness.desc(),
            models.Client.last_name,
            models.Client.first_name,
            models.Client.id,
        )
        .limit(limit)
    )
