import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Text,
    func,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, InstrumentedAttribute, Mapped, mapped_column
from sqlalchemy.sql.elements import ColumnElement, Grouping

from client_document_search.embeddings import EMBEDDING_DIMENSIONS

# Deterministic constraint names, so migrations can refer to them by name.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Client(Base):
    __tablename__ = "clients"
    # The app lower-cases emails before insert, so a plain unique constraint is
    # case-insensitive. The check stops any other writer from breaking that.
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    first_name: Mapped[str] = mapped_column(Text)
    last_name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    social_links: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def client_full_name() -> ColumnElement[str]:
    """First and last name as one string, for the typo match on the whole name.

    The space is a literal, not a bound parameter: a query only uses the full-name
    index when its expression is identical to the indexed one. The brackets match
    how Alembic reads the stored index back, so its model check (which compares
    text) sees the same expression. `op("||")` rather than `+`, which drops them.
    """
    first_name_and_space = Grouping(
        Client.first_name.op("||", return_type=Text)(literal_column("' '", Text))
    )
    return first_name_and_space.op("||", return_type=Text)(Client.last_name)


def _trigram_index(
    name: str,
    expression: ColumnElement[str] | InstrumentedAttribute[str] | InstrumentedAttribute[str | None],
) -> Index:
    """GIN trigram index on the normalised text, for client search's `LIKE '%word%'`
    and typo (`<%`) matches.

    `search_normalise` (lower-case, accents removed) is created by the migration
    that adds the per-field indexes.
    """
    normalised = func.search_normalise(expression).label(f"{name}_normalised")
    return Index(
        f"ix_clients_{name}_trgm",
        normalised,
        postgresql_using="gin",
        postgresql_ops={normalised.name: "gin_trgm_ops"},
    )


# Each index attaches itself to the clients table through the columns it indexes.
CLIENT_TRIGRAM_INDEXES = [
    *(
        _trigram_index(column.key, column)
        for column in (Client.first_name, Client.last_name, Client.email, Client.description)
    ),
    _trigram_index("full_name", client_full_name()),
]


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Title and content embedded together (docs/decisions.md, decision 2). Nullable:
    # documents stored before embeddings existed have none until re-embedded.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    embedding_model: Mapped[str | None] = mapped_column(Text)


class DocumentSummary(Base):
    """A document's key facts, generated on the first request for them (decision 6).

    Documents can't be edited, so a stored summary never goes stale.
    """

    __tablename__ = "document_summaries"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    # `schemas.DocumentFacts` as JSON: its shape is checked when it is generated.
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB)
    model: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# SQLAlchemy types expressions by their Python value, which for a tsvector is `str`.
type TsVector = ColumnElement[str]

# Postgres's `english` configuration with accents removed before stemming, so
# "muller" matches "Müller". Created by migration 7d3ab18a65a2.
# Literals, not bound parameters: a query only uses the full-text index when its
# expression is identical to the indexed one, including these constants.
TEXT_SEARCH_CONFIG = text("'english_unaccent'::regconfig")


def text_search_vector(column: InstrumentedAttribute[str], weight: str | None = None) -> TsVector:
    vector = func.to_tsvector(TEXT_SEARCH_CONFIG, column, type_=TSVECTOR)
    if weight is None:
        return vector
    return func.setweight(vector, text(f"'{weight}'::\"char\""), type_=TSVECTOR)


def document_search_vector() -> TsVector:
    """Words of the title (weight A) and content (weight B), stemmed for English and
    with accents removed.

    The title weighs more in ranking: it usually names what the document is.
    """
    return text_search_vector(Document.title, "A").op("||", return_type=TSVECTOR)(
        text_search_vector(Document.content, "B")
    )


DOCUMENT_SEARCH_INDEX = Index(
    "ix_documents_search_vector_unaccent",
    document_search_vector().label("search_vector"),
    postgresql_using="gin",
)
