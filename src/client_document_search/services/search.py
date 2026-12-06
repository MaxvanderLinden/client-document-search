"""Search across clients and documents (docs/decisions.md, decision 3).

Each type has its own retriever, because clients and documents are matched by
different methods whose scores can't be compared. `merge` then fixes the order of
the combined list. Keeping it a pure function lets the ordering policy be tested
and changed on its own.
"""

import logging
from time import perf_counter
from uuid import UUID

from psycopg import errors as pg_errors
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search import schemas
from client_document_search.config import Settings
from client_document_search.embeddings import Embedder
from client_document_search.errors import SearchTimeoutError
from client_document_search.query_expander import QueryExpander
from client_document_search.services.client_search import find_clients
from client_document_search.services.clients import get_client
from client_document_search.services.document_search import find_documents
from client_document_search.timing import stage, timed_stages

logger = logging.getLogger(__name__)

# Separate caps, so many matches of one type can't crowd out the other.
MAX_CLIENT_RESULTS = 10
MAX_DOCUMENT_RESULTS = 10


async def search(
    session: AsyncSession,
    query: str,
    settings: Settings,
    embedder: Embedder,
    *,
    client_id: UUID | None = None,
    expander: QueryExpander | None = None,
) -> list[schemas.SearchResult]:
    """With `client_id`, every result belongs to that client.

    Raises `ClientNotFoundError` for an unknown `client_id`: an empty list would read
    as "this client has no such document", and `SearchTimeoutError` when the database
    cancels a statement past its limit. Logs one line per search: see `_log`.

    The model's query expansion is skipped when a client matches the query by name or
    email: the query names a person, and waiting a second on the model, and sending the
    name to it, would add nothing (decision 9).
    """
    start = perf_counter()
    with timed_stages() as timings:
        try:
            if client_id is not None:
                await get_client(session, client_id)
            with stage("clients"):
                matches = await find_clients(
                    session,
                    query,
                    limit=MAX_CLIENT_RESULTS,
                    fuzzy_threshold=settings.client_fuzzy_threshold,
                    client_id=client_id,
                )
            documents = await find_documents(
                session,
                query,
                embedder=embedder,
                limit=MAX_DOCUMENT_RESULTS,
                similarity_threshold=settings.document_similarity_threshold,
                client_id=client_id,
                expander=None if matches.names_a_client else expander,
            )
        except DBAPIError as exc:
            if not isinstance(exc.orig, pg_errors.QueryCanceled):
                raise
            # A stage records its time even when it fails, so the slow one shows here.
            logger.warning(
                "search timed out query_words=%d %s", len(query.split()), _stages(timings)
            )
            raise SearchTimeoutError from exc
    results = merge(matches.results, documents)
    _log(
        query,
        scoped=client_id is not None,
        clients=len(matches.results),
        documents=len(documents),
        total_ms=(perf_counter() - start) * 1000,
        stage_ms=timings,
    )
    return results


def _log(
    query: str,
    *,
    scoped: bool,
    clients: int,
    documents: int,
    total_ms: float,
    stage_ms: dict[str, float],
) -> None:
    """One `key=value` line: result counts and where the time went.

    Never the query itself, which can name a client (docs/decisions.md, decision 7).
    Its word count stays: short and many-word queries cost differently.
    """
    fields: dict[str, object] = {
        "query_words": len(query.split()),
        "scoped": str(scoped).lower(),
        "clients": clients,
        "documents": documents,
        "total_ms": f"{total_ms:.1f}",
    }
    logger.info(
        "search %s %s",
        " ".join(f"{key}={value}" for key, value in fields.items()),
        _stages(stage_ms),
    )


def _stages(stage_ms: dict[str, float]) -> str:
    return " ".join(f"{name}_ms={ms:.1f}" for name, ms in stage_ms.items())


def merge(
    clients: list[schemas.ClientResult],
    documents: list[schemas.DocumentResult],
    *,
    max_clients: int = MAX_CLIENT_RESULTS,
    max_documents: int = MAX_DOCUMENT_RESULTS,
) -> list[schemas.SearchResult]:
    """Clients first, then documents, each kept in the order its retriever ranked it.

    The caps are applied here too, so the response stays bounded whatever a
    retriever returns.
    """
    return [*clients[:max_clients], *documents[:max_documents]]
