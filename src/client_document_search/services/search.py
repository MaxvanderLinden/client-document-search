"""Search across clients and documents (docs/decisions.md, decision 3).

Each type has its own retriever, because clients and documents are matched by
different methods whose scores can't be compared. `merge` then fixes the order of
the combined list. Keeping it a pure function lets the ordering policy be tested
and changed on its own.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search import schemas
from client_document_search.config import Settings
from client_document_search.embeddings import Embedder
from client_document_search.services.client_search import find_clients
from client_document_search.services.clients import get_client
from client_document_search.services.document_search import find_documents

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
) -> list[schemas.SearchResult]:
    """With `client_id`, every result belongs to that client.

    Raises `ClientNotFoundError` for an unknown `client_id`: an empty list would read
    as "this client has no such document".
    """
    if client_id is not None:
        await get_client(session, client_id)
    clients = await find_clients(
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
    )
    return merge(clients, documents)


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
