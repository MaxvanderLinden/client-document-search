"""add document summaries

A document's key facts are generated on the first request for them and stored here,
so later requests don't call the model again (docs/decisions.md, decision 6). One
row per document, deleted with it.

Revision ID: c41e8b2d9f07
Revises: aaf74f6fa669
Create Date: 2026-12-03 21:40:12.418305

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c41e8b2d9f07"
down_revision: str | Sequence[str] | None = "aaf74f6fa669"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "document_summaries",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("facts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_summaries_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("document_id", name=op.f("pk_document_summaries")),
    )


def downgrade() -> None:
    op.drop_table("document_summaries")
