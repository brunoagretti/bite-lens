"""Transport-independent use case errors."""

from enum import StrEnum

from pydantic import BaseModel, Field


class ErrorCode(StrEnum):
    UNAUTHENTICATED = "unauthenticated"
    CSRF_REJECTED = "csrf_rejected"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    VALIDATION_ERROR = "validation_error"
    RATE_LIMITED = "rate_limited"
    HTTP_ERROR = "http_error"
    INTERNAL_ERROR = "internal_error"


class ErrorView(BaseModel):
    code: ErrorCode
    message: str
    fields: dict[str, str] = Field(default_factory=dict)
    request_id: str


class DomainError(Exception):
    def __init__(self, code: ErrorCode, message: str, **fields: str) -> None:
        super().__init__(message)
        self.code = code
        self.fields = fields
