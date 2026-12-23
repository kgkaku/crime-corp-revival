"""Shared domain exceptions mapped to consistent HTTP JSON error responses."""

from __future__ import annotations

from http import HTTPStatus


class BackendError(Exception):
    """Base error carrying an HTTP status and machine-readable error code."""

    status: HTTPStatus = HTTPStatus.INTERNAL_SERVER_ERROR
    code: str = "internal_error"

    def __init__(self, message: str, *, code: str | None = None, status: HTTPStatus | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status


class ValidationError(BackendError):
    """Raised when client input fails schema or business validation."""

    status = HTTPStatus.BAD_REQUEST
    code = "invalid_request"


class NotFoundError(BackendError):
    """Raised when a requested resource does not exist."""

    status = HTTPStatus.NOT_FOUND
    code = "not_found"


class ConflictError(BackendError):
    """Raised on uniqueness, stack limit, or optimistic concurrency conflicts."""

    status = HTTPStatus.CONFLICT
    code = "conflict"


class InsufficientFundsError(BackendError):
    """Raised when a currency debit would produce a negative wallet balance."""

    status = HTTPStatus.UNPROCESSABLE_ENTITY
    code = "insufficient_funds"
