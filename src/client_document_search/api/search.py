from typing import Annotated

from fastapi import APIRouter, Query

from client_document_search import schemas
from client_document_search.config import SettingsDep
from client_document_search.db import SessionDep
from client_document_search.embeddings import EmbedderDep
from client_document_search.services import search as service

router = APIRouter(tags=["search"])


@router.get(
    "/search",
    summary="Search clients and documents",
    description=(
        "Clients come first, then documents, each best match first and capped at "
        f"{service.MAX_CLIENT_RESULTS} and {service.MAX_DOCUMENT_RESULTS} results. "
        "No matches returns an empty list."
    ),
)
async def search(
    q: Annotated[
        schemas.SearchQuery,
        Query(description="Search text. Surrounding whitespace is ignored."),
    ],
    session: SessionDep,
    settings: SettingsDep,
    embedder: EmbedderDep,
) -> list[schemas.SearchResult]:
    return await service.search(session, q, settings, embedder)
