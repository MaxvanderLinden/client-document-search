from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from client_document_search.api import health
from client_document_search.config import Settings
from client_document_search.db import create_engine, create_sessionmaker


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # Engine lives for the app's lifetime; nothing connects at import time.
        engine = create_engine(resolved_settings)
        app.state.sessionmaker = create_sessionmaker(engine)
        yield
        await engine.dispose()

    app = FastAPI(title="Client Document Search", lifespan=lifespan)
    app.include_router(health.router)
    return app


app = create_app()
