from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, status
from fastapi.openapi.models import Example

from client_document_search import schemas
from client_document_search.api.validation import validation_error_response
from client_document_search.db import SessionDep
from client_document_search.embeddings import EmbedderDep
from client_document_search.errors import ClientNotFoundError, DuplicateEmailError
from client_document_search.services import clients as service

router = APIRouter(prefix="/clients", tags=["clients"])

CLIENT_ID_EXAMPLES: dict[str, Example] = {
    "sample_client": Example(
        summary="John Doe, from the sample data",
        description=(
            "A shortcut: exists once the sample data is loaded. To follow the README, "
            "create Emma Keller with `POST /clients` and use her `id` instead: the "
            "example document is hers."
        ),
        value=schemas.JOHN_ID,
    ),
}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a client",
    responses={
        status.HTTP_409_CONFLICT: {"description": "A client with this email already exists"},
        status.HTTP_413_CONTENT_TOO_LARGE: {"description": "Request body too large"},
        **validation_error_response(
            "A required field is missing or a value is invalid",
            loc=["body", "email"],
            msg="value is not a valid email address: An email address must have an @-sign.",
            type_="value_error",
            input_="emma.keller",
            ctx={"reason": "An email address must have an @-sign."},
        ),
    },
)
async def create_client(data: schemas.ClientCreate, session: SessionDep) -> schemas.Client:
    try:
        return await service.create_client(session, data)
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A client with this email already exists",
        ) from exc


@router.post(
    "/{client_id}/documents",
    status_code=status.HTTP_201_CREATED,
    summary="Add a document to a client",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Client not found"},
        status.HTTP_413_CONTENT_TOO_LARGE: {"description": "Request body too large"},
        **validation_error_response(
            "The client id is not a UUID, or a required field is missing or invalid",
            loc=["body", "title"],
            msg="Field required",
            type_="missing",
            input_={"content": "Utility bill for March 2026."},
        ),
    },
)
async def add_document(
    client_id: Annotated[
        UUID,
        Path(
            description=(
                "The client's id: the `id` returned by `POST /clients`, or `client.id` in "
                "a search result."
            ),
            openapi_examples=CLIENT_ID_EXAMPLES,
        ),
    ],
    data: schemas.DocumentCreate,
    session: SessionDep,
    embedder: EmbedderDep,
) -> schemas.Document:
    try:
        return await service.add_document(session, client_id, data, embedder)
    except ClientNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Client not found"
        ) from exc
