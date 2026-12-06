from typing import Annotated

from fastapi import APIRouter, Query, status
from fastapi.openapi.models import Example

from client_document_search import schemas
from client_document_search.api.validation import validation_error_response
from client_document_search.config import SettingsDep
from client_document_search.db import SessionDep
from client_document_search.embeddings import EmbedderDep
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
        "No matches returns an empty list."
    ),
    responses={
        status.HTTP_200_OK: {
            "content": {
                "application/json": {
                    "example": [schemas.EXAMPLE_CLIENT_RESULT, schemas.EXAMPLE_DOCUMENT_RESULT]
                }
            }
        },
        **validation_error_response(
            "`q` is missing, blank or longer than 500 characters",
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
) -> list[schemas.SearchResult]:
    return await service.search(session, q, settings, embedder)
