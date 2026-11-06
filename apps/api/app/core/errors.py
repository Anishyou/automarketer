"""AppError and the error envelope: {"error": {code, message, details, request_id}}."""

from collections.abc import Mapping
from typing import Any

import structlog
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.middleware import SECURITY_HEADERS, redact_path

log = structlog.get_logger()

HTTP_CODES = {404: "not_found", 405: "method_not_allowed"}


class AppError(Exception):
    def __init__(
        self,
        code: str,
        status: int,
        message: str,
        details: dict[str, Any] | None = None,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message
        self.details = details or {}
        self.headers = headers


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = {
        "code": code,
        "message": message,
        "details": details or {},
        "request_id": request.state.request_id,
    }
    return JSONResponse({"error": body}, status_code=status, headers=headers)


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return error_response(
        request, exc.status, exc.code, exc.message, exc.details, headers=exc.headers
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # loc/msg/type only: pydantic's input and ctx can echo secrets and may not be JSON.
    errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return error_response(
        request, 422, "validation_error", "Request validation failed", {"errors": errors}
    )


async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code = HTTP_CODES.get(exc.status_code, "http_error")
    return error_response(request, exc.status_code, code, exc.detail, headers=exc.headers)


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = request.state.request_id
    log.exception("unhandled_error", path=redact_path(request.url.path), request_id=request_id)
    # Runs outside the user middleware (in ServerErrorMiddleware), so it adds their headers itself.
    headers = {"X-Request-ID": request_id, **SECURITY_HEADERS}
    return error_response(request, 500, "internal_error", "Internal server error", headers=headers)
