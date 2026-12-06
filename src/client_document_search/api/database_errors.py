"""JSON responses for the failures no router maps: the database's, and the unexpected.

A database error's message can quote a search query, an email or a document, so it is
logged here without the message (docs/decisions.md, decision 7).
"""

import logging
import traceback
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import exc

logger = logging.getLogger(__name__)

# The database can't be reached or is too slow, or every pooled connection is busy: the
# caller can try again. Anything else it raises is a bug.
UNAVAILABLE = (exc.OperationalError, exc.InterfaceError, exc.TimeoutError)

DATABASE_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Database unavailable"},
}


async def _database_error(request: Request, error: Exception) -> JSONResponse:
    original = getattr(error, "orig", None)
    # The path, never the full URL: the query string holds `q`. The stack frames show
    # where it failed without the values.
    logger.error(
        "database error %s sqlstate=%s on %s %s\n%s",
        type(original or error).__name__,
        getattr(original, "sqlstate", None),
        request.method,
        request.url.path,
        "".join(traceback.format_tb(error.__traceback__)),
    )
    if isinstance(error, UNAVAILABLE):
        return JSONResponse({"detail": "Database unavailable"}, status.HTTP_503_SERVICE_UNAVAILABLE)
    return _internal_server_error()


async def _unexpected_error(_request: Request, _error: Exception) -> JSONResponse:
    # Starlette re-raises after this, so the server still logs the traceback.
    return _internal_server_error()


def _internal_server_error() -> JSONResponse:
    return JSONResponse({"detail": "Internal server error"}, status.HTTP_500_INTERNAL_SERVER_ERROR)


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(exc.SQLAlchemyError, _database_error)
    app.add_exception_handler(Exception, _unexpected_error)
