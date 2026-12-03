from typing import Annotated

from fastapi import APIRouter, Query, status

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
    responses={
        status.HTTP_200_OK: {
            "content": {
                "application/json": {
                    "example": [schemas.EXAMPLE_CLIENT_RESULT, schemas.EXAMPLE_DOCUMENT_RESULT]
                }
            }
        }
    },
)
async def search(
    q: Annotated[
        schemas.SearchQuery,
        Query(
            description="Search text. Surrounding whitespace is ignored.",
            examples=["address proof"],
        ),
    ],
    session: SessionDep,
    settings: SettingsDep,
    embedder: EmbedderDep,
) -> list[schemas.SearchResult]:
    return await service.search(session, q, settings, embedder)
