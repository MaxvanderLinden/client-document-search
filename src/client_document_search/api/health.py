from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import DBAPIError

from client_document_search import db
from client_document_search.db import SessionDep
from client_document_search.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    summary="Check that the API is up and can reach the database",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Database unreachable"}},
)
async def health(session: SessionDep) -> HealthResponse:
    try:
        await db.ping(session)
    except DBAPIError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable"
        ) from exc
    return HealthResponse(status="ok")
