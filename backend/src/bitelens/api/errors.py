from collections.abc import Iterable

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from bitelens.api.dependencies import CSRF_HEADER
from bitelens.errors import DomainError, ErrorCode, ErrorView

STATUSES = {
    ErrorCode.UNAUTHENTICATED: 401,
    ErrorCode.CSRF_REJECTED: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CONFLICT: 409,
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.INTERNAL_ERROR: 500,
}


def documented_errors(*statuses: int) -> dict[int | str, dict[str, object]]:
    return {status: {"model": ErrorView} for status in statuses}


def error_response(
    request: Request,
    code: ErrorCode,
    message: str,
    *,
    fields: dict[str, str] | None = None,
    status: int | None = None,
) -> JSONResponse:
    error = ErrorView(
        code=code,
        message=message,
        fields=fields or {},
        request_id=request.state.request_id,
    )
    return JSONResponse(
        error.model_dump(mode="json"),
        status_code=status or STATUSES[code],
        headers={"X-Request-ID": error.request_id, "Cache-Control": "no-store"},
    )


async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
    return error_response(request, exc.code, str(exc), fields=exc.fields)


def _location(location: Iterable[str | int]) -> str:
    return ".".join(map(str, location))


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    if any(tuple(err["loc"]) == ("header", CSRF_HEADER) for err in errors):
        return error_response(request, ErrorCode.CSRF_REJECTED, "CSRF token is missing or invalid")
    # Pydantic's message and input can include submitted payload fragments.
    fields = {_location(error["loc"]): str(error["type"]) for error in errors}
    return error_response(request, ErrorCode.VALIDATION_ERROR, "Invalid request", fields=fields)


async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.HTTP_ERROR
    message = "Resource not found" if exc.status_code == 404 else "Request failed"
    response = error_response(request, code, message, status=exc.status_code)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    return error_response(request, ErrorCode.INTERNAL_ERROR, "An unexpected error occurred")
