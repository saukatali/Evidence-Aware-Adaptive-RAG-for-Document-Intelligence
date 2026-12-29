import re
from fastapi import Request, status
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from app.core.config import settings
from app.core.logging import logger


def _is_origin_allowed(origin: str) -> bool:
    if origin in (settings.CORS_ORIGINS or []):
        return True
    pattern = getattr(settings, "CORS_ORIGIN_REGEX", "") or ""
    if pattern:
        try:
            return bool(re.match(pattern, origin))
        except re.error:
            return False
    return False


def _get_cors_headers(request: Request) -> dict:
    origin = request.headers.get("origin")
    headers = {}
    if origin and _is_origin_allowed(origin):
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
        headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, Accept, X-Requested-With"
        headers["Vary"] = "Origin"
    return headers


class EvidenceAIException(Exception):
    def __init__(self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST, error_code: str = "BAD_REQUEST", data: dict = None):
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.data = data or {}
        super().__init__(message)


class NotFoundException(EvidenceAIException):
    def __init__(self, message: str = "Resource not found"):
        super().__init__(message=message, status_code=status.HTTP_404_NOT_FOUND, error_code="NOT_FOUND")


class UnauthorizedException(EvidenceAIException):
    def __init__(self, message: str = "Invalid credentials or expired session"):
        super().__init__(message=message, status_code=status.HTTP_401_UNAUTHORIZED, error_code="UNAUTHORIZED")


class ForbiddenException(EvidenceAIException):
    def __init__(self, message: str = "You do not have permission to access this resource"):
        super().__init__(message=message, status_code=status.HTTP_403_FORBIDDEN, error_code="FORBIDDEN")


class ValidationException(EvidenceAIException):
    def __init__(self, message: str = "Invalid request parameters", data: dict = None):
        super().__init__(message=message, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, error_code="VALIDATION_ERROR", data=data)


class PayloadTooLargeException(EvidenceAIException):
    def __init__(self, message: str = "File exceeds maximum allowed upload size", data: dict = None):
        super().__init__(message=message, status_code=status.HTTP_413_CONTENT_TOO_LARGE, error_code="PAYLOAD_TOO_LARGE", data=data)


async def evidenceai_exception_handler(request: Request, exc: EvidenceAIException):
    logger.warning(f"Handled application exception on {request.method} {request.url.path}: [{exc.error_code}] {exc.message}")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "message": exc.message,
            "error_code": exc.error_code,
            "data": exc.data
        },
        headers=_get_cors_headers(request)
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    first_error = errors[0]["msg"] if errors else "Validation failed"
    logger.warning(f"Request validation error on {request.method} {request.url.path}: {first_error}")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "success": False,
            "message": f"Validation error: {first_error}",
            "error_code": "VALIDATION_ERROR",
            "data": {"details": errors}
        },
        headers=_get_cors_headers(request)
    )


async def generic_exception_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled server error on {request.method} {request.url.path}: {str(exc)}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "message": "An internal server error occurred while processing your request. Please try again.",
            "error_code": "INTERNAL_SERVER_ERROR"
        },
        headers=_get_cors_headers(request)
    )
