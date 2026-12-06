from uuid import UUID

from psycopg import errors as pg_errors
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from client_document_search import models, schemas
from client_document_search.embeddings import Embedder, embed_one
from client_document_search.errors import (
    ClientNotFoundError,
    DocumentNotFoundError,
    DuplicateEmailError,
)

# Constraint names come from the naming convention in models.py.
EMAIL_UNIQUE_CONSTRAINT = "uq_clients_email"
DOCUMENT_CLIENT_FK = "fk_documents_client_id_clients"


async def create_client(
    session: AsyncSession, data: schemas.ClientCreate, *, client_id: UUID | None = None
) -> schemas.Client:
    """`client_id` is for the sample data, whose ids are fixed so the API docs can use them.

    The API always leaves it to the database.
    """
    client = models.Client(**data.model_dump())
    if client_id is not None:
        client.id = client_id
    session.add(client)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if _violated(exc, pg_errors.UniqueViolation, EMAIL_UNIQUE_CONSTRAINT):
            raise DuplicateEmailError(data.email) from exc
        raise
    return schemas.Client.model_validate(client)


async def add_document(
    session: AsyncSession,
    client_id: UUID,
    data: schemas.DocumentCreate,
    embedder: Embedder,
    *,
    document_id: UUID | None = None,
) -> schemas.Document:
    """`document_id` is for the sample data, like `create_client`'s `client_id`."""
    # Embedded before the insert, so the document is searchable by meaning as soon as
    # it is stored (docs/decisions.md, decision 5). The model is local and fast.
    embedding = await embed_one(embedder, f"{data.title}\n\n{data.content}")
    # Insert and let the foreign key reject unknown clients: one round trip, and no
    # window between checking the client exists and inserting.
    document = models.Document(
        client_id=client_id,
        **data.model_dump(),
        embedding=embedding,
        embedding_model=embedder.model_name,
    )
    if document_id is not None:
        document.id = document_id
    session.add(document)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if _violated(exc, pg_errors.ForeignKeyViolation, DOCUMENT_CLIENT_FK):
            raise ClientNotFoundError(client_id) from exc
        raise
    return schemas.Document.model_validate(document)


async def get_client(session: AsyncSession, client_id: UUID) -> schemas.Client:
    client = await session.get(models.Client, client_id)
    if client is None:
        raise ClientNotFoundError(client_id)
    return schemas.Client.model_validate(client)


async def get_document(
    session: AsyncSession, client_id: UUID, document_id: UUID
) -> schemas.Document:
    """Raises `DocumentNotFoundError` unless the document belongs to this client.

    An unknown client is the same 404, as for summaries: the document isn't at this URL.
    """
    document = await session.scalar(
        select(models.Document)
        .where(models.Document.id == document_id, models.Document.client_id == client_id)
        .options(defer(models.Document.embedding))
    )
    if document is None:
        raise DocumentNotFoundError(document_id)
    return schemas.Document.model_validate(document)


def _violated(exc: IntegrityError, error_type: type[pg_errors.Error], constraint: str) -> bool:
    return isinstance(exc.orig, error_type) and exc.orig.diag.constraint_name == constraint
