"""index client full name for typo search

Client search ORs its word matches with a typo match on the full name and email.
A query can only use indexes when every branch of an OR can, so the typo match
was a sequential scan of every client, and the trigram indexes went unused.

The typo match now uses the indexable `<%` operator, which the email index already
serves. This adds the one index it was missing: the full name. The expression must
stay identical to `client_full_name()` in models.py, or queries won't use it.

Revision ID: aaf74f6fa669
Revises: 7d3ab18a65a2
Create Date: 2026-12-03 00:22:50.026100

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "aaf74f6fa669"
down_revision: str | Sequence[str] | None = "7d3ab18a65a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_clients_full_name_trgm "
            "ON clients USING gin "
            "(search_normalise(first_name || ' ' || last_name) gin_trgm_ops)"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_clients_full_name_trgm")
