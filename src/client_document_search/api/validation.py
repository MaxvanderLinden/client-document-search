from typing import Any

from fastapi import status

from client_document_search import schemas


def validation_error_response(
    description: str,
    *,
    loc: list[str | int],
    msg: str,
    type_: str,
    input_: object,
    ctx: dict[str, object] | None = None,
) -> dict[int | str, dict[str, Any]]:
    """A `responses=` entry that shows what this route's 422 really looks like.

    FastAPI's default 422 entry is a generic placeholder (`"string"`, `0`); this keeps
    its schema but replaces the example with a realistic error.
    """
    error: dict[str, Any] = {"type": type_, "loc": loc, "msg": msg, "input": input_}
    if ctx is not None:
        error["ctx"] = ctx
    return {
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": description,
            "model": schemas.HTTPValidationError,
            "content": {
                "application/json": {
                    "example": {"detail": [error]},
                }
            },
        }
    }
