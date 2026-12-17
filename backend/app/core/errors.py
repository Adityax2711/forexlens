"""Domain exceptions and their HTTP mapping."""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    status_code = 400
    code = "app_error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class AuthError(AppError):
    status_code = 401
    code = "unauthorized"


class ValidationFailure(AppError):
    status_code = 422
    code = "validation_error"


class MissingDataError(AppError):
    """Required financial data (fee rule / rate) is not available. Never guessed."""

    status_code = 422
    code = "missing_data"


class ProviderUnavailableError(AppError):
    status_code = 503
    code = "provider_unavailable"


class RateLimitError(AppError):
    status_code = 429
    code = "rate_limited"


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
            headers=headers,
        )
