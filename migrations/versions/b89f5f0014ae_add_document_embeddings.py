"""add document embeddings

Document matching (docs/decisions.md, decision 2) also compares embeddings, stored
with pgvector. Both columns are nullable: existing documents have no embedding
until they are re-embedded, and are still found by full-text search.

No vector index yet: an exact scan is fast at this scale. An HNSW index is the
next step when it isn't (decision 2, Later).

Revision ID: b89f5f0014ae
Revises: 75dbe3580be3
Create Date: 2026-12-02 23:01:42.903321

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

# revision identifiers, used by Alembic.
revision: str = "b89f5f0014ae"
down_revision: str | Sequence[str] | None = "75dbe3580be3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Fixed here rather than imported, so this revision never changes after it ships.
EMBEDDING_DIMENSIONS = 512


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("documents", sa.Column("embedding", Vector(EMBEDDING_DIMENSIONS)))
    op.add_column("documents", sa.Column("embedding_model", sa.Text()))


def downgrade() -> None:
    op.drop_column("documents", "embedding_model")
    op.drop_column("documents", "embedding")
    op.execute("DROP EXTENSION IF EXISTS vector")
