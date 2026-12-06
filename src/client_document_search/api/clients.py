from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Request, Response, status
from fastapi.openapi.models import Example

from client_document_search import schemas
from client_document_search.api.validation import (
    malformed_id_response,
    validation_error_response,
)
from client_document_search.db import SessionDep
from client_document_search.embeddings import EmbedderDep
from client_document_search.errors import (
    ClientNotFoundError,
    DocumentNotFoundError,
    DuplicateEmailError,
)
from client_document_search.services import clients as service

router = APIRouter(prefix="/clients", tags=["clients"])

# John Doe and his electricity bill exist once the sample data is loaded. Routes that
# take both ids use examples with the same name, so they pair up.
SAMPLE_DATA = (
    "From the sample data: `docker compose exec api python -m client_document_search.seed`."
)
SAMPLE_CLIENT_ID_EXAMPLES: dict[str, Example] = {
    "john_doe": Example(summary="John Doe", description=SAMPLE_DATA, value=schemas.JOHN_ID),
}
SAMPLE_DOCUMENT_ID_EXAMPLES: dict[str, Example] = {
    "john_doe": Example(
        summary="John Doe's electricity bill",
        description=SAMPLE_DATA,
        value=str(schemas.EXAMPLE_DOCUMENT_ID),
    ),
}
# Adding a document follows the README instead, which adds one to a new client.
ADD_DOCUMENT_CLIENT_ID_EXAMPLES: dict[str, Example] = {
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


def _created_at(url_path: str) -> dict[int | str, dict[str, Any]]:
    """Documents the `Location` header of a `201`."""
    header = {"description": f"The new resource's URL: `{url_path}`", "schema": {"type": "string"}}
    return {status.HTTP_201_CREATED: {"headers": {"Location": header}}}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a client",
    responses={
        **_created_at("/clients/{client_id}"),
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
async def create_client(
    data: schemas.ClientCreate, session: SessionDep, request: Request, response: Response
) -> schemas.Client:
    try:
        client = await service.create_client(session, data)
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A client with this email already exists",
        ) from exc
    response.headers["Location"] = str(
        request.app.url_path_for("get_client", client_id=str(client.id))
    )
    return client


@router.post(
    "/{client_id}/documents",
    status_code=status.HTTP_201_CREATED,
    summary="Add a document to a client",
    responses={
        **_created_at("/clients/{client_id}/documents/{document_id}"),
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
            openapi_examples=ADD_DOCUMENT_CLIENT_ID_EXAMPLES,
        ),
    ],
    data: schemas.DocumentCreate,
    session: SessionDep,
    embedder: EmbedderDep,
    request: Request,
    response: Response,
) -> schemas.Document:
    try:
        document = await service.add_document(session, client_id, data, embedder)
    except ClientNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Client not found"
        ) from exc
    response.headers["Location"] = str(
        request.app.url_path_for(
            "get_document", client_id=str(client_id), document_id=str(document.id)
        )
    )
    return document


@router.get(
    "/{client_id}",
    summary="Get a client",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Client not found"},
        **malformed_id_response("The client id is not a UUID", param="client_id"),
    },
)
async def get_client(
    client_id: Annotated[
        UUID,
        Path(
            description="The client's id: the `id` returned by `POST /clients`, or "
            "`client.id` in a search result.",
            openapi_examples=SAMPLE_CLIENT_ID_EXAMPLES,
        ),
    ],
    session: SessionDep,
) -> schemas.Client:
    try:
        return await service.get_client(session, client_id)
    except ClientNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Client not found"
        ) from exc


@router.get(
    "/{client_id}/documents/{document_id}",
    summary="Get a client's document",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "The client has no document with this id"},
        **malformed_id_response("The client id or document id is not a UUID", param="document_id"),
    },
)
async def get_document(
    client_id: Annotated[
        UUID,
        Path(
            description="The client's id: `client.id` in a search result.",
            openapi_examples=SAMPLE_CLIENT_ID_EXAMPLES,
        ),
    ],
    document_id: Annotated[
        UUID,
        Path(
            description=(
                "The document's id: the `id` returned by `POST "
                "/clients/{client_id}/documents`, or `document.id` in a search result."
            ),
            openapi_examples=SAMPLE_DOCUMENT_ID_EXAMPLES,
        ),
    ],
    session: SessionDep,
) -> schemas.Document:
    try:
        return await service.get_document(session, client_id, document_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found"
        ) from exc
