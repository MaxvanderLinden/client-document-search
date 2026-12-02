"""Client matching and ranking (docs/decisions.md, decision 1).

Both the query and the fields are compared after `search_normalise`
(lower-case, accents removed), so "MÜLLER" finds "Müller". A client matches when:

- every query word appears in its first name, last name, email or description, or
- the whole query closely matches its full name or email (a typo match, by trigram
  `word_similarity`).

Results are ranked in tiers, best first:

1. the query is exactly the client's email or full name
2. every word appears in the name or email
3. every word appears somewhere, but at least one only in the description
4. typo matches only

Within a tier, the closer trigram match comes first, then last name, first name
and id, so the order is always the same.
"""

from sqlalchemy import ColumnElement, and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from client_document_search import models, schemas

# Each word adds a LIKE per field, so this bounds the size of the SQL. Words after
# this are ignored: ten words is far more than a client lookup needs.
MAX_QUERY_WORDS = 10
LIKE_ESCAPE = "\\"


def like_pattern(word: str) -> str:
    """`%word%`, with LIKE's own wildcards escaped so `%` and `_` match literally."""
    escaped = (
        word.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", LIKE_ESCAPE + "%")
        .replace("_", LIKE_ESCAPE + "_")
    )
    return f"%{escaped}%"


def _normalised(
    expression: ColumnElement[str] | InstrumentedAttribute[str] | InstrumentedAttribute[str | None],
) -> ColumnElement[str]:
    return func.search_normalise(expression)


async def find_clients(
    session: AsyncSession, query: str, *, limit: int, fuzzy_threshold: float
) -> list[schemas.ClientResult]:
    words = query.split()[:MAX_QUERY_WORDS]
    phrase = _normalised(literal(" ".join(words)))
    patterns = [_normalised(literal(like_pattern(word))) for word in words]

    fields: dict[schemas.ClientField, ColumnElement[str]] = {
        "first_name": _normalised(models.Client.first_name),
        "last_name": _normalised(models.Client.last_name),
        "email": _normalised(models.Client.email),
        "description": _normalised(models.Client.description),
    }
    full_name = _normalised(models.Client.first_name + " " + models.Client.last_name)

    def contains_any_word(field: schemas.ClientField) -> ColumnElement[bool]:
        return or_(*(fields[field].like(p, escape=LIKE_ESCAPE) for p in patterns))

    def every_word_in(*names: schemas.ClientField) -> ColumnElement[bool]:
        return and_(
            *(or_(*(fields[name].like(p, escape=LIKE_ESCAPE) for name in names)) for p in patterns)
        )

    name_similarity = func.word_similarity(phrase, full_name)
    email_similarity = func.word_similarity(phrase, fields["email"])
    name_is_close = name_similarity >= fuzzy_threshold
    email_is_close = email_similarity >= fuzzy_threshold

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

    statement = (
        select(models.Client, *(flag.label(name) for name, flag in matched.items()))
        .where(or_(in_any_field, name_is_close, email_is_close))
        .order_by(
            tier,
            func.greatest(name_similarity, email_similarity).desc(),
            models.Client.last_name,
            models.Client.first_name,
            models.Client.id,
        )
        .limit(limit)
    )
    rows = (await session.execute(statement)).all()
    results: list[schemas.ClientResult] = []
    for client, *flags in rows:
        results.append(
            schemas.ClientResult(
                client=schemas.Client.model_validate(client),
                # A NULL description makes its flag NULL, which counts as no match.
                matched_on=[name for name, flag in zip(matched, flags, strict=True) if flag],
            )
        )
    return results
