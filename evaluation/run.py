"""Load the corpus, then score each variant of document search on the labelled queries."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search import models, schemas
from client_document_search.embeddings import Embedder
from client_document_search.query_expander import QueryExpander
from client_document_search.services import clients
from client_document_search.services.document_search import rank_documents
from client_document_search.services.search import MAX_DOCUMENT_RESULTS
from evaluation import metrics
from evaluation.corpus import CORPUS
from evaluation.queries import QUERIES, EvalQuery, Kind


@dataclass(frozen=True)
class Variant:
    name: str
    by_words: bool
    expand_concepts: bool
    by_meaning: bool
    # Ask a language model for queries the concept list doesn't know (QUERY_EXPANSION).
    expand_with_model: bool = False


VARIANTS = (
    Variant("words", by_words=True, expand_concepts=False, by_meaning=False),
    Variant("words + concepts", by_words=True, expand_concepts=True, by_meaning=False),
    Variant("meaning", by_words=False, expand_concepts=False, by_meaning=True),
    Variant("words + meaning", by_words=True, expand_concepts=False, by_meaning=True),
    Variant("words + concepts + meaning", by_words=True, expand_concepts=True, by_meaning=True),
    Variant(
        "words + concepts + meaning + model",
        by_words=True,
        expand_concepts=True,
        by_meaning=True,
        expand_with_model=True,
    ),
)
# What search does with QUERY_EXPANSION off, the default; the CI quality check uses it.
SHIPPED = VARIANTS[-2]


@dataclass(frozen=True)
class QueryResult:
    query: EvalQuery
    # Corpus keys, best first, as many as search returns.
    returned: list[str]

    @property
    def missed(self) -> list[str]:
        return sorted(self.query.relevant.difference(self.returned))

    @property
    def wrong(self) -> list[str]:
        return [key for key in self.returned if key not in self.query.relevant]


@dataclass(frozen=True)
class Score:
    variant: Variant
    threshold: float
    results: list[QueryResult]

    def _with_relevant(self, kind: Kind | None = None) -> list[QueryResult]:
        return [
            r for r in self.results if r.query.relevant and (kind is None or r.query.kind == kind)
        ]

    def recall(self, kind: Kind | None = None) -> float:
        """Mean share of each query's relevant documents returned, over queries that have any."""
        return metrics.mean(
            [metrics.recall(r.returned, r.query.relevant) for r in self._with_relevant(kind)]
        )

    def mrr(self) -> float:
        return metrics.mean(
            [metrics.reciprocal_rank(r.returned, r.query.relevant) for r in self._with_relevant()]
        )

    def precision(self) -> float:
        """Share of all documents returned, for queries with relevant ones, that are relevant."""
        results = self._with_relevant()
        returned = sum(len(r.returned) for r in results)
        wrong = sum(len(r.wrong) for r in results)
        return (returned - wrong) / returned if returned else 0.0

    def unrelated_empty(self) -> tuple[int, int]:
        """How many unrelated queries returned nothing, out of how many."""
        unrelated = [r for r in self.results if not r.query.relevant]
        return sum(not r.returned for r in unrelated), len(unrelated)


async def load_corpus(session: AsyncSession, embedder: Embedder) -> dict[UUID, str]:
    """Store the corpus through the service layer; returns each document's corpus key by id.

    The scores assume these are the only documents, so the database must start empty.
    """
    if await session.scalar(select(func.count()).select_from(models.Document)):
        msg = "evaluation needs a database without documents"
        raise RuntimeError(msg)
    keys: dict[UUID, str] = {}
    for eval_client in CORPUS:
        client = await clients.create_client(
            session,
            schemas.ClientCreate(
                first_name=eval_client.first_name,
                last_name=eval_client.last_name,
                email=eval_client.email,
                description=eval_client.description,
            ),
        )
        for eval_document in eval_client.documents:
            document = await clients.add_document(
                session,
                client.id,
                schemas.DocumentCreate(title=eval_document.title, content=eval_document.content),
                embedder,
            )
            keys[document.id] = eval_document.key
    return keys


async def evaluate(
    session: AsyncSession,
    embedder: Embedder,
    keys: dict[UUID, str],
    variant: Variant,
    threshold: float,
    expander: QueryExpander | None = None,
) -> Score:
    if variant.expand_with_model and expander is None:
        msg = f"{variant.name} needs a query expander"
        raise ValueError(msg)
    results: list[QueryResult] = []
    for query in QUERIES:
        ranking = await rank_documents(
            session,
            query.text,
            embedder=embedder,
            similarity_threshold=threshold,
            by_words=variant.by_words,
            expand_concepts=variant.expand_concepts,
            by_meaning=variant.by_meaning,
            expander=expander if variant.expand_with_model else None,
        )
        returned = [keys[id_] for id_ in ranking.ids[:MAX_DOCUMENT_RESULTS]]
        results.append(QueryResult(query, returned))
    return Score(variant, threshold, results)
