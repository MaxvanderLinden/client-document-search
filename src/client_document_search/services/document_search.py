"""Document matching and ranking (docs/decisions.md, decisions 2 and 4).

Two rankings of the same documents, fused:

- **Words**: Postgres full-text search over title and content (English stemming,
  so "statements" finds "statement", with accents ignored, so "muller" finds
  "Müller"). A query naming a KYC concept ("address
  proof") also matches the document types that satisfy it ("utility bill"); see
  `query_expansion`. Documents with the query's own words rank first, then by
  `ts_rank_cd`, where title words weigh more than content words.
- **Meaning**: cosine similarity of the query's embedding to each document's,
  above `document_similarity_threshold`.

Reciprocal rank fusion merges the two: it needs only each list's order, so the
two methods' scores never have to be put on one scale.
"""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from functools import reduce
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from sqlalchemy.sql.elements import ColumnElement

from client_document_search import models, schemas
from client_document_search.embeddings import Embedder, embed_one
from client_document_search.models import TsVector
from client_document_search.query_expander import QueryExpander
from client_document_search.services.client_search import MAX_QUERY_WORDS
from client_document_search.services.query_expansion import Concept, concepts_for
from client_document_search.timing import stage

# SQLAlchemy types expressions by their Python value, which for a tsquery is `str`.
type TsQuery = ColumnElement[str]

# How deep each ranking goes before fusion. Well past the 10 results returned, so
# a document ranked low by one method can still be lifted by the other.
CANDIDATES_PER_RANKING = 50
# The usual constant from the RRF paper (Cormack et al., 2009); it damps the gap
# between the first few ranks.
RRF_K = 60
# `**` rather than `<b>`: the snippet stays plain text, so no caller is invited to
# insert document text into a page as HTML.
SNIPPET_OPTIONS = (
    'StartSel=**, StopSel=**, MaxWords=35, MinWords=15, MaxFragments=2, FragmentDelimiter=" … "'
)


async def find_documents(
    session: AsyncSession,
    query: str,
    *,
    embedder: Embedder,
    limit: int,
    similarity_threshold: float,
    client_id: UUID | None = None,
    expander: QueryExpander | None = None,
) -> list[schemas.DocumentResult]:
    ranking = await rank_documents(
        session,
        query,
        embedder=embedder,
        similarity_threshold=similarity_threshold,
        client_id=client_id,
        expander=expander,
    )
    concept_queries = _concept_queries(ranking.concepts)
    # Any single word, for `matched_on` and the snippet: the word ranking needs all of
    # them, but they can be spread over title and content.
    any_word = reduce(
        _or,
        (
            func.plainto_tsquery(models.TEXT_SEARCH_CONFIG, word, type_=TSQUERY)
            for word in query.split()[:MAX_QUERY_WORDS]
        ),
    )
    with stage("load"):
        return await _results(
            session,
            ranking.ids[:limit],
            reduce(_or, concept_queries.values(), any_word),
            concept_queries,
            found_by_meaning=ranking.found_by_meaning,
        )


@dataclass(frozen=True)
class Ranking:
    ids: list[UUID]
    found_by_meaning: set[UUID]
    # The concepts the word ranking searched for, from the list or the model.
    concepts: list[Concept]


async def rank_documents(
    session: AsyncSession,
    query: str,
    *,
    embedder: Embedder,
    similarity_threshold: float,
    by_words: bool = True,
    expand_concepts: bool = True,
    by_meaning: bool = True,
    client_id: UUID | None = None,
    expander: QueryExpander | None = None,
) -> Ranking:
    """Document ids, best first, from the rankings switched on.

    Search uses all three. The switches exist so evaluation/ can measure what each
    part adds. With `client_id`, both rankings see only that client's documents.
    With an `expander`, a query that names no listed concept asks it for one.
    """
    words_ranking: list[UUID] = []
    concepts: list[Concept] = []
    if by_words:
        if expand_concepts:
            concepts = await _concepts(session, query, expander)
        # Every word must match (decision 4). `plainto_tsquery` reads no operators, so
        # a leading `-` or an `or` in what someone typed doesn't negate or widen it.
        words = func.plainto_tsquery(models.TEXT_SEARCH_CONFIG, query, type_=TSQUERY)
        concept_queries = _concept_queries(concepts).values()
        with stage("words"):
            words_ranking = await _ids(
                session, _rank_by_words(words, reduce(_or, concept_queries, words)), client_id
            )
    meaning_ranking: list[UUID] = []
    if by_meaning:
        with stage("embedding"):
            query_vector = await embed_one(embedder, query)
        with stage("meaning"):
            meaning_ranking = await _ids(
                session,
                _rank_by_meaning(query_vector, embedder.model_name, similarity_threshold),
                client_id,
            )
    return Ranking(
        ids=reciprocal_rank_fusion([words_ranking, meaning_ranking]),
        found_by_meaning=set(meaning_ranking),
        concepts=concepts,
    )


async def _concepts(
    session: AsyncSession, query: str, expander: QueryExpander | None
) -> list[Concept]:
    """Listed concepts first: the model is asked only when none matches (decision 9).

    So a listed query like `address proof` stays deterministic, offline and free.
    """
    listed = concepts_for(query)
    if listed or expander is None:
        return listed
    # End the read transaction, so the connection goes back to the pool while the
    # model works, as for summaries.
    await session.commit()
    with stage("expansion"):
        suggested = await expander.expand(query)
    return [suggested] if suggested else []


def reciprocal_rank_fusion[T: Hashable](
    rankings: Sequence[Sequence[T]], *, k: int = RRF_K
) -> list[T]:
    """Order items by the sum of 1 / (k + rank) over the rankings that contain them.

    An item found by both methods beats one found by a single method at a similar
    rank. Ties keep the order items were first seen in, so earlier rankings win.
    """
    scores: dict[T, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1 / (k + rank)
    return sorted(scores, key=scores.__getitem__, reverse=True)


def _concept_queries(concepts: list[Concept]) -> dict[Concept, TsQuery]:
    return {concept: _any_phrase(concept) for concept in concepts}


def _any_phrase(concept: Concept) -> TsQuery:
    phrases = (
        func.phraseto_tsquery(models.TEXT_SEARCH_CONFIG, phrase, type_=TSQUERY)
        for phrase in concept.expansions
    )
    return reduce(_or, phrases)


def _or(left: TsQuery, right: TsQuery) -> TsQuery:
    return left.op("||", return_type=TSQUERY)(right)


def _matches(vector: TsVector, query: TsQuery) -> ColumnElement[bool]:
    return vector.bool_op("@@")(query)


def _rank_by_words(words: TsQuery, words_or_concepts: TsQuery) -> Select[UUID]:
    vector = models.document_search_vector()
    return (
        select(models.Document.id)
        .where(_matches(vector, words_or_concepts))
        .order_by(
            _matches(vector, words).desc(),
            func.ts_rank_cd(vector, words_or_concepts).desc(),
            models.Document.created_at.desc(),
            models.Document.id,
        )
        .limit(CANDIDATES_PER_RANKING)
    )


def _rank_by_meaning(query_vector: list[float], model_name: str, threshold: float) -> Select[UUID]:
    distance = models.Document.embedding.cosine_distance(query_vector)
    return (
        select(models.Document.id)
        # Vectors from another model live in a different space; comparing them is noise.
        .where(models.Document.embedding_model == model_name, distance <= 1 - threshold)
        .order_by(distance, models.Document.id)
        .limit(CANDIDATES_PER_RANKING)
    )


async def _ids(
    session: AsyncSession, statement: Select[UUID], client_id: UUID | None
) -> list[UUID]:
    if client_id is not None:
        statement = statement.where(models.Document.client_id == client_id)
    return list((await session.scalars(statement)).all())


async def _results(
    session: AsyncSession,
    ranked: list[UUID],
    any_word_or_concept: TsQuery,
    concept_queries: dict[Concept, TsQuery],
    *,
    found_by_meaning: set[UUID],
) -> list[schemas.DocumentResult]:
    """Load the ranked documents with their owner, snippet and match details.

    Done only for the final few ids: `ts_headline` re-parses the whole content.
    """
    if not ranked:
        return []
    vector = models.document_search_vector()
    statement = (
        select(
            models.Document,
            *(
                models.Client,
                func.ts_headline(
                    models.TEXT_SEARCH_CONFIG,
                    models.Document.content,
                    any_word_or_concept,
                    SNIPPET_OPTIONS,
                ),
                _matches(models.text_search_vector(models.Document.title), any_word_or_concept),
                _matches(models.text_search_vector(models.Document.content), any_word_or_concept),
                *(_matches(vector, concept_query) for concept_query in concept_queries.values()),
            ),
        )
        .join(models.Client, models.Client.id == models.Document.client_id)
        .where(models.Document.id.in_(ranked))
        .options(defer(models.Document.embedding))
    )
    # Columns after the document vary with the number of concepts, so they're untyped.
    rows = {
        document.id: (document, rest)
        for document, *rest in (await session.execute(statement)).all()
    }

    results: list[schemas.DocumentResult] = []
    # A document deleted since it was ranked is skipped.
    for document_id in (id_ for id_ in ranked if id_ in rows):
        document, (client, snippet, in_title, in_content, *concept_flags) = rows[document_id]
        matched_on: list[schemas.DocumentMatch] = []
        if in_title:
            matched_on.append("title")
        if in_content:
            matched_on.append("content")
        if document_id in found_by_meaning:
            matched_on.append("meaning")
        expanded = [c for c, flag in zip(concept_queries, concept_flags, strict=True) if flag]
        results.append(
            schemas.DocumentResult(
                document=schemas.Document.model_validate(document),
                client=schemas.ClientSummary.model_validate(client),
                snippet=snippet,
                matched_on=matched_on,
                expanded_from=[concept.name for concept in expanded],
                # All from one source: the model is asked only when no listed concept matched.
                expanded_by=expanded[0].source if expanded else None,
            )
        )
    return results
