from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.openapi.models import Example

from client_document_search import schemas
from client_document_search.api.clients import SAMPLE_CLIENT_ID_EXAMPLES
from client_document_search.api.validation import validation_error_response
from client_document_search.config import SettingsDep
from client_document_search.db import SessionDep
from client_document_search.embeddings import EmbedderDep
from client_document_search.errors import ClientNotFoundError, SearchTimeoutError
from client_document_search.query_expander import QueryExpanderDep
from client_document_search.services import search as service

router = APIRouter(tags=["search"])

# The README's example searches, offered in Swagger's "Try it out". They find the
# sample data: `docker compose exec api python -m client_document_search.seed`.
QUERY_EXAMPLES: dict[str, Example] = {
    "email_domain": Example(
        summary="Client by email domain",
        description="Finds john.doe@neviswealth.com.",
        value="NevisWealth",
    ),
    "kyc_concept": Example(
        summary="Documents by KYC concept",
        description="Finds documents that prove an address, such as a utility bill.",
        value="address proof",
    ),
    "meaning": Example(
        summary="Document by meaning alone",
        description="Finds the property valuation report, which shares no word with it.",
        value="home appraisal",
    ),
    "no_match": Example(summary="No match", description="Returns `[]`.", value="pizza"),
}


@router.get(
    "/search",
    summary="Search clients and documents",
    description=(
        "Clients come first, then documents, each best match first and capped at "
        f"{service.MAX_CLIENT_RESULTS} and {service.MAX_DOCUMENT_RESULTS} results. "
        "No matches returns an empty list. With `client_id`, every result belongs to "
        "that client, for example to find one client's proof of address."
    ),
    responses={
        status.HTTP_200_OK: {
            "content": {
                "application/json": {
                    "example": [schemas.EXAMPLE_CLIENT_RESULT, schemas.EXAMPLE_DOCUMENT_RESULT]
                }
            }
        },
        status.HTTP_404_NOT_FOUND: {"description": "`client_id` names no client"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "The search ran past the database's time limit, or the database "
            "is unavailable"
        },
        **validation_error_response(
            "`q` is missing, blank or longer than 500 characters, or `client_id` is not a UUID",
            loc=["query", "q"],
            msg="String should have at least 1 character",
            type_="string_too_short",
            input_="   ",
            ctx={"min_length": 1},
        ),
    },
)
async def search(
    q: Annotated[
        schemas.SearchQuery,
        Query(
            description="Search text. Surrounding whitespace is ignored.",
            openapi_examples=QUERY_EXAMPLES,
        ),
    ],
    session: SessionDep,
    settings: SettingsDep,
    embedder: EmbedderDep,
    expander: QueryExpanderDep,
    client_id: Annotated[
        UUID | None,
        Query(
            description="Only this client and their documents: `client.id` in a search "
            "result, or the `id` returned by `POST /clients`.",
            openapi_examples=SAMPLE_CLIENT_ID_EXAMPLES,
        ),
    ] = None,
) -> list[schemas.SearchResult]:
    try:
        return await service.search(
            session, q, settings, embedder, client_id=client_id, expander=expander
        )
    except ClientNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Client not found"
        ) from exc
    except SearchTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The search took too long; try a more specific query",
        ) from exc
