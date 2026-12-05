"""Document summaries: generated on the first request, then stored (decision 6)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search import models, schemas
from client_document_search.errors import DocumentNotFoundError, SummariesNotConfiguredError
from client_document_search.summaries import Summariser


async def get_summary(
    session: AsyncSession, client_id: UUID, document_id: UUID, summariser: Summariser | None
) -> schemas.DocumentSummary:
    """The stored summary, or a new one when there is none.

    Raises `DocumentNotFoundError` when the document doesn't belong to the client,
    `SummariesNotConfiguredError` without a model, and `SummaryGenerationError` (from
    the summariser) when the model fails. Nothing is stored on failure.
    """
    document = (
        await session.execute(
            select(models.Document.title, models.Document.content).where(
                models.Document.id == document_id, models.Document.client_id == client_id
            )
        )
    ).one_or_none()
    if document is None:
        raise DocumentNotFoundError(document_id)
    stored = await session.get(models.DocumentSummary, document_id)
    if stored is not None:
        return _to_schema(stored)
    if summariser is None:
        raise SummariesNotConfiguredError

    # End the read transaction, so no connection sits idle in one while the model works.
    await session.commit()
    facts = await summariser.summarise(document.title, document.content)

    # Two first requests at once both call the model; the first stored answer wins
    # and both return it.
    await session.execute(
        insert(models.DocumentSummary)
        .values(
            document_id=document_id,
            facts=facts.model_dump(mode="json"),
            model=summariser.model_name,
        )
        .on_conflict_do_nothing(index_elements=[models.DocumentSummary.document_id])
    )
    await session.commit()
    winner = await session.scalars(
        select(models.DocumentSummary)
        .where(models.DocumentSummary.document_id == document_id)
        .execution_options(populate_existing=True)
    )
    return _to_schema(winner.one())


def _to_schema(summary: models.DocumentSummary) -> schemas.DocumentSummary:
    return schemas.DocumentSummary(
        document_id=summary.document_id,
        facts=schemas.DocumentFacts.model_validate(summary.facts),
        generated_by=summary.model,
        created_at=summary.created_at,
    )
