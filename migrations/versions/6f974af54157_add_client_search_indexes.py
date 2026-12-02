"""add client search indexes

Client matching (docs/decisions.md, decision 1) compares normalised text:
lower-cased with accents removed, so "Müller" matches "muller". Trigram indexes
let `LIKE '%word%'` on that text use an index instead of scanning every client.

Revision ID: 6f974af54157
Revises: 4e0ff27af2c8
Create Date: 2026-12-02 22:24:51.797215

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6f974af54157"
down_revision: str | Sequence[str] | None = "4e0ff27af2c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# One index per field, so a match can be reported per field (`matched_on`).
TRIGRAM_INDEXES = {
    "ix_clients_first_name_trgm": "first_name",
    "ix_clients_last_name_trgm": "last_name",
    "ix_clients_email_trgm": "email",
    "ix_clients_description_trgm": "description",
}


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    # unaccent() is only STABLE (its dictionary could change), so it can't be used
    # in an index. Naming the dictionary explicitly makes the result fixed, which is
    # the usual way to declare a wrapper IMMUTABLE.
    op.execute(
        """
        CREATE FUNCTION search_normalise(value text) RETURNS text
        LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
        RETURN lower(public.unaccent('public.unaccent'::regdictionary, value))
        """
    )
    # The clients table already exists, so build the indexes without locking writes.
    with op.get_context().autocommit_block():
        for name, column in TRIGRAM_INDEXES.items():
            op.execute(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} "
                f"ON clients USING gin (search_normalise({column}) gin_trgm_ops)"
            )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name in TRIGRAM_INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
    op.execute("DROP FUNCTION IF EXISTS search_normalise(text)")
    op.execute("DROP EXTENSION IF EXISTS unaccent")
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
