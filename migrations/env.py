import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from client_document_search.config import Settings
from client_document_search.models import Base

config = context.config
# Tests run migrations in-process and keep their own logging setup.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
# Tests pass their database URL in; everything else reads it from Settings.
database_url: str = config.attributes.get("database_url") or Settings().database_url

# Fail fast instead of queueing behind a long-held lock and blocking all traffic
# on the table while waiting.
LOCK_TIMEOUT = "5s"
# Upper bound for any single migration statement; long data migrations should
# be split or run outside the startup path.
STATEMENT_TIMEOUT = "60s"


def run_with_timeouts() -> None:
    with context.begin_transaction():
        context.execute(f"SET lock_timeout = '{LOCK_TIMEOUT}'")
        context.execute(f"SET statement_timeout = '{STATEMENT_TIMEOUT}'")
        context.run_migrations()


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    run_with_timeouts()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    run_with_timeouts()


async def run_migrations_online() -> None:
    engine = create_async_engine(database_url)
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
