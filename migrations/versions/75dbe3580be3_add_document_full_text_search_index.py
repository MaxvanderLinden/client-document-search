"""add document full-text search index

Document matching (docs/decisions.md, decision 2) runs Postgres full-text search
over the title (weight A) and content (weight B). The expression must stay
identical to `document_search_vector()` in models.py, or queries won't use it.

Revision ID: 75dbe3580be3
Revises: 6f974af54157
Create Date: 2026-12-02 22:53:10.258201

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "75dbe3580be3"
down_revision: str | Sequence[str] | None = "6f974af54157"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The documents table already exists, so build the index without locking writes.
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_documents_search_vector ON documents "
            "USING gin ((setweight(to_tsvector('english'::regconfig, title), 'A'::\"char\") "
            "|| setweight(to_tsvector('english'::regconfig, content), 'B'::\"char\")))"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_documents_search_vector")
