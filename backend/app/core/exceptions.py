from typing import Any, Dict, Optional
from datetime import datetime, timezone
from fastapi import HTTPException, status


class CustomHTTPException(HTTPException):
    """Custom HTTP exception with additional context"""
    
    def __init__(
        self,
        status_code: int,
        detail: str,
        error_code: str = "UNKNOWN_ERROR",
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[datetime] = None,
    ):
        super().__init__(status_code=status_code, detail=detail)
        self.error_code = error_code
        self.details = details or {}
        self.timestamp = timestamp or datetime.now(timezone.utc)


# Authentication & Authorization Exceptions
class AuthenticationError(CustomHTTPException):
    def __init__(self, detail: str = "Authentication required", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            error_code="AUTHENTICATION_REQUIRED",
            details=details,
        )


class InvalidCredentialsError(CustomHTTPException):
    def __init__(self, detail: str = "Invalid credentials", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            error_code="INVALID_CREDENTIALS",
            details=details,
        )


class TokenExpiredError(CustomHTTPException):
    def __init__(self, detail: str = "Token has expired", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            error_code="TOKEN_EXPIRED",
            details=details,
        )


class InsufficientPermissionsError(CustomHTTPException):
    def __init__(self, detail: str = "Insufficient permissions", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
            error_code="INSUFFICIENT_PERMISSIONS",
            details=details,
        )


# Resource Exceptions
class ResourceNotFoundError(CustomHTTPException):
    def __init__(self, resource_type: str, resource_id: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{resource_type} with id '{resource_id}' not found",
            error_code="RESOURCE_NOT_FOUND",
            details=details or {"resource_type": resource_type, "resource_id": resource_id},
        )


class ResourceAlreadyExistsError(CustomHTTPException):
    def __init__(self, resource_type: str, identifier: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{resource_type} with identifier '{identifier}' already exists",
            error_code="RESOURCE_ALREADY_EXISTS",
            details=details or {"resource_type": resource_type, "identifier": identifier},
        )


class ResourceInUseError(CustomHTTPException):
    def __init__(self, resource_type: str, resource_id: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{resource_type} with id '{resource_id}' is currently in use",
            error_code="RESOURCE_IN_USE",
            details=details or {"resource_type": resource_type, "resource_id": resource_id},
        )


# Validation Exceptions
class ValidationError(CustomHTTPException):
    def __init__(self, detail: str, field: Optional[str] = None, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=detail,
            error_code="VALIDATION_ERROR",
            details=details or {"field": field} if field else details,
        )


class InvalidFileFormatError(CustomHTTPException):
    def __init__(self, allowed_formats: list, received_format: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid file format '{received_format}'. Allowed formats: {', '.join(allowed_formats)}",
            error_code="INVALID_FILE_FORMAT",
            details=details or {
                "allowed_formats": allowed_formats,
                "received_format": received_format
            },
        )


class FileSizeExceededError(CustomHTTPException):
    def __init__(self, max_size_mb: int, actual_size_mb: float, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size {actual_size_mb:.2f}MB exceeds maximum allowed size of {max_size_mb}MB",
            error_code="FILE_SIZE_EXCEEDED",
            details=details or {
                "max_size_mb": max_size_mb,
                "actual_size_mb": actual_size_mb
            },
        )


# Processing Exceptions
class DocumentProcessingError(CustomHTTPException):
    def __init__(self, document_id: str, error_message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Document processing failed: {error_message}",
            error_code="DOCUMENT_PROCESSING_ERROR",
            details=details or {"document_id": document_id, "error_message": error_message},
        )


class AIServiceError(CustomHTTPException):
    def __init__(self, service_name: str, error_message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI service '{service_name}' error: {error_message}",
            error_code="AI_SERVICE_ERROR",
            details=details or {"service_name": service_name, "error_message": error_message},
        )


class VectorSearchError(CustomHTTPException):
    def __init__(self, error_message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Vector search failed: {error_message}",
            error_code="VECTOR_SEARCH_ERROR",
            details=details or {"error_message": error_message},
        )


# Rate Limiting Exceptions
class RateLimitExceededError(CustomHTTPException):
    def __init__(self, retry_after: Optional[int] = None, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later.",
            error_code="RATE_LIMIT_EXCEEDED",
            details=details or {"retry_after": retry_after},
        )


# Database Exceptions
class DatabaseError(CustomHTTPException):
    def __init__(self, operation: str, error_message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database operation '{operation}' failed: {error_message}",
            error_code="DATABASE_ERROR",
            details=details or {"operation": operation, "error_message": error_message},
        )


class DatabaseConnectionError(CustomHTTPException):
    def __init__(self, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection failed. Service temporarily unavailable.",
            error_code="DATABASE_CONNECTION_ERROR",
            details=details,
        )


# External Service Exceptions
class ExternalServiceError(CustomHTTPException):
    def __init__(self, service_name: str, error_message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"External service '{service_name}' error: {error_message}",
            error_code="EXTERNAL_SERVICE_ERROR",
            details=details or {"service_name": service_name, "error_message": error_message},
        )


class ServiceUnavailableError(CustomHTTPException):
    def __init__(self, service_name: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Service '{service_name}' is currently unavailable",
            error_code="SERVICE_UNAVAILABLE",
            details=details or {"service_name": service_name},
        )


# Business Logic Exceptions
class BusinessLogicError(CustomHTTPException):
    def __init__(self, detail: str, error_code: str = "BUSINESS_LOGIC_ERROR", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
            error_code=error_code,
            details=details,
        )


class ConversationLimitExceededError(CustomHTTPException):
    def __init__(self, user_id: str, limit: int, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"User has exceeded the maximum number of conversations ({limit})",
            error_code="CONVERSATION_LIMIT_EXCEEDED",
            details=details or {"user_id": user_id, "limit": limit},
        )


class DocumentLimitExceededError(CustomHTTPException):
    def __init__(self, user_id: str, limit: int, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"User has exceeded the maximum number of documents ({limit})",
            error_code="DOCUMENT_LIMIT_EXCEEDED",
            details=details or {"user_id": user_id, "limit": limit},
        )


# Utility Functions
def create_error_response(
    status_code: int,
    message: str,
    error_code: str = "UNKNOWN_ERROR",
    details: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Create standardized error response"""
    return {
        "error": {
            "code": error_code,
            "message": message,
            "details": details or {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    }


def handle_database_error(error: Exception, operation: str) -> None:
    """Convert database errors to appropriate HTTP exceptions"""
    error_str = str(error)
    
    # Handle specific database error types
    if "connection" in error_str.lower():
        raise DatabaseConnectionError(details={"original_error": error_str})
    elif "unique constraint" in error_str.lower() or "duplicate key" in error_str.lower():
        raise ResourceAlreadyExistsError("Resource", "unknown", {"original_error": error_str})
    elif "foreign key constraint" in error_str.lower():
        raise ResourceInUseError("Resource", "unknown", {"original_error": error_str})
    else:
        raise DatabaseError(operation, error_str)


def handle_ai_service_error(error: Exception, service_name: str) -> None:
    """Convert AI service errors to appropriate HTTP exceptions"""
    error_str = str(error)
    
    # Handle specific AI service error types
    if "timeout" in error_str.lower():
        raise ServiceUnavailableError(service_name, {"reason": "timeout", "original_error": error_str})
    elif "rate limit" in error_str.lower() or "quota" in error_str.lower():
        raise RateLimitExceededError(details={"service": service_name, "original_error": error_str})
    elif "invalid api key" in error_str.lower() or "unauthorized" in error_str.lower():
        raise AIServiceError(service_name, "Authentication failed")
    else:
        raise AIServiceError(service_name, error_str)