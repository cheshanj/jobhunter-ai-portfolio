"""Structured API error responses."""
from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

_STATUS_CODES = {
    400: "bad_request",
    401: "authentication_required",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "validation_failed",
    429: "rate_limited",
}


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    field: str | None = None,
    details: Any | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Return the stable API error envelope."""
    payload: dict[str, Any] = {"error": {"code": code, "message": message}}
    if field:
        payload["error"]["field"] = field
    if details is not None:
        payload["error"]["details"] = details
    response_headers = {"X-Error-Code": code}
    if headers:
        response_headers.update(headers)
    return JSONResponse(status_code=status_code, content=payload, headers=response_headers)


def _status_message(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "HTTP error"


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Convert HTTPException responses from FastAPI/Starlette into the envelope."""
    detail = exc.detail
    code = _STATUS_CODES.get(exc.status_code, "http_error")
    field = None
    details = None

    if isinstance(detail, dict):
        code = str(detail.get("code") or code)
        message = str(detail.get("message") or detail.get("detail") or _status_message(exc.status_code))
        field_value = detail.get("field")
        field = str(field_value) if field_value else None
        details = detail.get("details")
    elif detail:
        message = str(detail)
    else:
        message = _status_message(exc.status_code)

    return error_response(exc.status_code, code, message, field=field, details=details, headers=exc.headers)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return request validation errors with a stable top-level code and first field."""
    errors = exc.errors()
    first = errors[0] if errors else {}
    loc = first.get("loc") or []
    field = ".".join(str(part) for part in loc if part not in {"body", "query", "path"})
    message = str(first.get("msg") or "Request validation failed.")
    return error_response(
        422,
        "validation_failed",
        message,
        field=field or None,
        details=errors,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Hide server internals from clients while preserving logs for diagnosis."""
    logger.exception("Unhandled API error on %s %s", request.method, request.url.path)
    return error_response(500, "internal_server_error", "Internal server error.")
