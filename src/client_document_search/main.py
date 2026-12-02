from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from client_document_search.api import clients, health, search
from client_document_search.config import Settings
from client_document_search.db import create_engine, create_sessionmaker

# Rejected with 413 before the body is read into memory. Well above the largest valid
# document (100,000 characters, at most ~600 KB as escaped JSON).
MAX_REQUEST_BODY_BYTES = 1024 * 1024


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # Engine lives for the app's lifetime; nothing connects at import time.
        engine = create_engine(resolved_settings)
        app.state.sessionmaker = create_sessionmaker(engine)
        yield
        await engine.dispose()

    app = FastAPI(
        title="Client Document Search", lifespan=lifespan, max_body_size=MAX_REQUEST_BODY_BYTES
    )
    # Set here, not in the lifespan, so tests that skip the lifespan still have it.
    app.state.settings = resolved_settings
    app.include_router(clients.router)
    app.include_router(search.router)
    app.include_router(health.router)
    return app


app = create_app()
