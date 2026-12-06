import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.concurrency import run_in_threadpool

from client_document_search.api import clients, health, search, summaries
from client_document_search.api.database_errors import DATABASE_RESPONSES, add_error_handlers
from client_document_search.auth import UNAUTHORIZED_RESPONSES, require_api_key
from client_document_search.config import Settings
from client_document_search.db import create_engine, create_sessionmaker
from client_document_search.embeddings import Embedder, Model2VecEmbedder
from client_document_search.query_expander import ClaudeQueryExpander, QueryExpander
from client_document_search.summaries import ClaudeSummariser, Summariser

# Rejected with 413 before the body is read into memory. Well above the largest valid
# document sent as UTF-8 (100,000 characters, at most ~600 KB). As ASCII-escaped JSON,
# 100,000 emoji reach 1.2 MB and are rejected.
MAX_REQUEST_BODY_BYTES = 1024 * 1024


def configure_logging() -> None:
    """Send this package's INFO lines, such as the one per search, to stderr.

    uvicorn configures only its own loggers, so without this they would be dropped.
    """
    logger = logging.getLogger("client_document_search")
    if logger.handlers:  # Already done: each app created in tests calls this again.
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def create_app(
    settings: Settings | None = None,
    embedder: Embedder | None = None,
    summariser: Summariser | None = None,
    query_expander: QueryExpander | None = None,
) -> FastAPI:
    """`embedder`, `summariser` and `query_expander` replace the configured ones.

    Tests pass fakes, so nothing they run calls a model.
    """
    resolved_settings = settings or Settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # Engine lives for the app's lifetime; nothing connects at import time.
        engine = create_engine(resolved_settings)
        app.state.sessionmaker = create_sessionmaker(engine)
        if embedder is None:
            # Loaded once per process, off the event loop: it reads the model from disk.
            app.state.embedder = await run_in_threadpool(
                Model2VecEmbedder, resolved_settings.embedding_model
            )
        claude = None if summariser else ClaudeSummariser.from_settings(resolved_settings)
        if claude is not None:
            app.state.summariser = claude
        expander = None if query_expander else ClaudeQueryExpander.from_settings(resolved_settings)
        if expander is not None:
            app.state.query_expander = expander
        yield
        if expander is not None:
            await expander.close()
        if claude is not None:
            await claude.close()
        await engine.dispose()

    app = FastAPI(
        title="Client Document Search", lifespan=lifespan, max_body_size=MAX_REQUEST_BODY_BYTES
    )
    # Set here, not in the lifespan, so tests that skip the lifespan still have them.
    app.state.settings = resolved_settings
    if embedder is not None:
        app.state.embedder = embedder
    # None (summaries return 503) unless a fake is passed or the lifespan finds a key.
    app.state.summariser = summariser
    # None (no model expansion) unless a fake is passed or QUERY_EXPANSION is on.
    app.state.query_expander = query_expander
    # Every route needs an API key when keys are configured, except the health check
    # (the deployment's probe) and the docs, which FastAPI serves outside routers.
    protected = [Depends(require_api_key)]
    # A route's own 503 description wins over the database one.
    responses = {**UNAUTHORIZED_RESPONSES, **DATABASE_RESPONSES}
    for router in (clients.router, summaries.router, search.router):
        app.include_router(router, dependencies=protected, responses=responses)
    app.include_router(health.router)
    add_error_handlers(app)
    return app


app = create_app()
