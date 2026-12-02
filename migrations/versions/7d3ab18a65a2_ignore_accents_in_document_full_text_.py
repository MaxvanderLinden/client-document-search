"""ignore accents in document full-text search

The `english` configuration keeps accents, so "muller" didn't find a document
about "Müller" by its words. `english_unaccent` runs the unaccent dictionary
(from the extension added for client search) before English stemming.

The full-text index is rebuilt on the new configuration: the new index is built
first, so searches keep an index throughout. The expression must stay identical
to `document_search_vector()` in models.py, or queries won't use it.

Revision ID: 7d3ab18a65a2
Revises: b89f5f0014ae
Create Date: 2026-12-02 23:38:41.059328

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7d3ab18a65a2"
down_revision: str | Sequence[str] | None = "b89f5f0014ae"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _search_vector(config: str) -> str:
    return (
        f"(setweight(to_tsvector('{config}'::regconfig, title), 'A'::\"char\") "
        f"|| setweight(to_tsvector('{config}'::regconfig, content), 'B'::\"char\"))"
    )


def upgrade() -> None:
    op.execute("CREATE TEXT SEARCH CONFIGURATION english_unaccent (COPY = english)")
    op.execute(
        "ALTER TEXT SEARCH CONFIGURATION english_unaccent "
        "ALTER MAPPING FOR hword, hword_part, word WITH unaccent, english_stem"
    )
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_documents_search_vector_unaccent "
            f"ON documents USING gin ({_search_vector('english_unaccent')})"
        )
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_documents_search_vector")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_documents_search_vector "
            f"ON documents USING gin ({_search_vector('english')})"
        )
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_documents_search_vector_unaccent")
    op.execute("DROP TEXT SEARCH CONFIGURATION IF EXISTS english_unaccent")
