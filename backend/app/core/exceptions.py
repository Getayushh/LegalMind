from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class LegalMindError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str = "bad_request",
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class NotFoundError(LegalMindError):
    def __init__(self, message: str = "Resource not found.", details: Any = None) -> None:
        super().__init__(message, status_code=404, code="not_found", details=details)


class UnauthorizedError(LegalMindError):
    def __init__(self, message: str = "Authentication required.", details: Any = None) -> None:
        super().__init__(message, status_code=401, code="unauthorized", details=details)


class ForbiddenError(LegalMindError):
    def __init__(self, message: str = "Insufficient permissions.", details: Any = None) -> None:
        super().__init__(message, status_code=403, code="forbidden", details=details)


class ConflictError(LegalMindError):
    def __init__(self, message: str = "Resource conflict.", details: Any = None) -> None:
        super().__init__(message, status_code=409, code="conflict", details=details)


class RateLimitError(LegalMindError):
    def __init__(self, message: str = "Rate limit exceeded. Please retry later.") -> None:
        super().__init__(message, status_code=429, code="rate_limited")


class ExternalServiceError(LegalMindError):
    def __init__(self, message: str, status_code: int = 502, code: str = "external_error") -> None:
        super().__init__(message, status_code=status_code, code=code)


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": request_id,
            },
            # Preserve top-level 'detail' for legacy clients expecting FastAPI's default shape
            "detail": message,
        },
        headers={"X-Request-ID": request_id},
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(LegalMindError)
    async def _handle_legalmind_error(request: Request, exc: LegalMindError) -> JSONResponse:
        return _error_response(request, exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(HTTPException)
    async def _handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        return _error_response(request, exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            request,
            422,
            "validation_error",
            "Request validation failed.",
            details=exc.errors(),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        return _error_response(
            request,
            500,
            "internal_error",
            "An unexpected internal error occurred.",
        )
