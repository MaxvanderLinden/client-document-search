"""API keys, sent as `Authorization: Bearer <key>` (docs/decisions.md, decision 7)."""

import hashlib
import secrets
from collections.abc import Mapping
from typing import Annotated, Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from client_document_search.config import SettingsDep

bearer = HTTPBearer(
    auto_error=False,
    description=(
        "An API key, sent as `Authorization: Bearer <key>`. A server with no keys "
        "configured, such as a local one, doesn't ask for it."
    ),
)

UNAUTHORIZED_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown API key"},
}


def hash_api_key(key: str) -> str:
    # A fast hash is enough: keys are 256 random bits, too many to guess, unlike
    # passwords, which need a slow one.
    return hashlib.sha256(key.encode()).hexdigest()


def is_known_key(key: str, key_hashes: Mapping[str, str]) -> bool:
    """Compares with every stored hash in constant time, so timing reveals nothing."""
    presented = hash_api_key(key)
    matches = [secrets.compare_digest(presented, stored) for stored in key_hashes.values()]
    return any(matches)


async def require_api_key(
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    if not settings.api_key_hashes:
        return
    if credentials is None or not is_known_key(credentials.credentials, settings.api_key_hashes):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or unknown API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
