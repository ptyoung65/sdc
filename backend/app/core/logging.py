import sys
import json
import logging
from typing import Any, Dict, Optional
from datetime import datetime, timezone
from pathlib import Path

import structlog
from structlog.stdlib import LoggerFactory
from structlog.processors import JSONRenderer, TimeStamper, add_log_level, StackInfoRenderer
from structlog._config import BoundLoggerLazyProxy

from app.core.config import settings


class CustomJSONRenderer:
    """Custom JSON renderer for structured logging"""
    
    def __call__(self, logger: logging.Logger, method_name: str, event_dict: Dict[str, Any]) -> str:
        # Add timestamp if not present
        if "timestamp" not in event_dict:
            event_dict["timestamp"] = datetime.now(timezone.utc).isoformat()
        
        # Add service information
        event_dict.update({
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT,
        })
        
        return json.dumps(event_dict, default=str, ensure_ascii=False)


class RequestContextProcessor:
    """Add request context to log records"""
    
    def __call__(self, logger: logging.Logger, method_name: str, event_dict: Dict[str, Any]) -> Dict[str, Any]:
        # This will be populated by middleware
        from contextvars import ContextVar
        
        request_id: ContextVar[Optional[str]] = ContextVar('request_id', default=None)
        user_id: ContextVar[Optional[str]] = ContextVar('user_id', default=None)
        
        if request_id.get():
            event_dict["request_id"] = request_id.get()
        
        if user_id.get():
            event_dict["user_id"] = user_id.get()
        
        return event_dict


def setup_logging():
    """Configure structured logging for the application"""
    
    # Configure stdlib logging
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, settings.LOG_LEVEL.upper()),
    )
    
    # Configure structlog
    processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        TimeStamper(fmt="ISO", utc=True),
        RequestContextProcessor(),
        StackInfoRenderer(),
    ]
    
    # Add appropriate renderer based on format
    if settings.LOG_FORMAT.lower() == "json":
        processors.append(CustomJSONRenderer())
    else:
        processors.append(
            structlog.dev.ConsoleRenderer(colors=settings.DEBUG)
        )
    
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    # Set log levels for third-party libraries
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)
    logging.getLogger("uvicorn.access").setLevel(logging.INFO)
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if settings.DEBUG_SQL else logging.WARNING
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("elasticsearch").setLevel(logging.WARNING)
    logging.getLogger("sentence_transformers").setLevel(logging.WARNING)
    logging.getLogger("transformers").setLevel(logging.WARNING)


# Create logger instance
logger: BoundLoggerLazyProxy = structlog.get_logger(__name__)


class LoggerMixin:
    """Mixin to add logging capabilities to classes"""
    
    @property
    def logger(self) -> BoundLoggerLazyProxy:
        return structlog.get_logger(self.__class__.__module__, self.__class__.__name__)


# Context managers for request tracing
from contextvars import ContextVar
from typing import Generator

request_id_var: ContextVar[Optional[str]] = ContextVar('request_id', default=None)
user_id_var: ContextVar[Optional[str]] = ContextVar('user_id', default=None)


def set_request_context(request_id: str, user_id: Optional[str] = None):
    """Set request context for logging"""
    request_id_var.set(request_id)
    if user_id:
        user_id_var.set(user_id)


def clear_request_context():
    """Clear request context"""
    request_id_var.set(None)
    user_id_var.set(None)


def get_request_context() -> Dict[str, Optional[str]]:
    """Get current request context"""
    return {
        "request_id": request_id_var.get(),
        "user_id": user_id_var.get(),
    }


# Performance logging utilities
import time
from functools import wraps
from typing import Callable, TypeVar, ParamSpec

P = ParamSpec('P')
T = TypeVar('T')


def log_execution_time(logger_instance: Optional[BoundLoggerLazyProxy] = None):
    """Decorator to log execution time of functions"""
    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        @wraps(func)
        def sync_wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            start_time = time.time()
            log_instance = logger_instance or logger
            
            try:
                result = func(*args, **kwargs)
                execution_time = time.time() - start_time
                
                log_instance.info(
                    "Function executed successfully",
                    function=func.__name__,
                    execution_time=f"{execution_time:.3f}s",
                    module=func.__module__,
                )
                return result
                
            except Exception as e:
                execution_time = time.time() - start_time
                log_instance.error(
                    "Function execution failed",
                    function=func.__name__,
                    execution_time=f"{execution_time:.3f}s",
                    module=func.__module__,
                    error=str(e),
                    error_type=type(e).__name__,
                )
                raise
        
        @wraps(func)
        async def async_wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            start_time = time.time()
            log_instance = logger_instance or logger
            
            try:
                result = await func(*args, **kwargs)
                execution_time = time.time() - start_time
                
                log_instance.info(
                    "Async function executed successfully",
                    function=func.__name__,
                    execution_time=f"{execution_time:.3f}s",
                    module=func.__module__,
                )
                return result
                
            except Exception as e:
                execution_time = time.time() - start_time
                log_instance.error(
                    "Async function execution failed",
                    function=func.__name__,
                    execution_time=f"{execution_time:.3f}s",
                    module=func.__module__,
                    error=str(e),
                    error_type=type(e).__name__,
                )
                raise
        
        # Return appropriate wrapper based on function type
        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        else:
            return sync_wrapper
    
    return decorator


# Audit logging utilities
class AuditLogger:
    """Specialized logger for audit events"""
    
    def __init__(self):
        self.logger = structlog.get_logger("audit")
    
    def log_user_action(
        self,
        user_id: str,
        action: str,
        resource: Optional[str] = None,
        resource_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ):
        """Log user actions for audit purposes"""
        self.logger.info(
            "User action performed",
            audit_type="user_action",
            user_id=user_id,
            action=action,
            resource=resource,
            resource_id=resource_id,
            details=details or {},
            ip_address=ip_address,
            user_agent=user_agent,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
    
    def log_system_event(
        self,
        event_type: str,
        details: Dict[str, Any],
        severity: str = "info",
    ):
        """Log system events for monitoring"""
        log_method = getattr(self.logger, severity.lower(), self.logger.info)
        
        log_method(
            "System event occurred",
            audit_type="system_event",
            event_type=event_type,
            details=details,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
    
    def log_security_event(
        self,
        event_type: str,
        user_id: Optional[str] = None,
        ip_address: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        severity: str = "warning",
    ):
        """Log security-related events"""
        log_method = getattr(self.logger, severity.lower(), self.logger.warning)
        
        log_method(
            "Security event detected",
            audit_type="security_event",
            event_type=event_type,
            user_id=user_id,
            ip_address=ip_address,
            details=details or {},
            timestamp=datetime.now(timezone.utc).isoformat(),
        )


# Create audit logger instance
audit_logger = AuditLogger()


# Log file configuration for production
def configure_file_logging(log_directory: str = "/var/log/sdc"):
    """Configure file-based logging for production environments"""
    if not settings.is_production:
        return
    
    log_path = Path(log_directory)
    log_path.mkdir(parents=True, exist_ok=True)
    
    # Configure rotating file handler
    import logging.handlers
    
    file_handler = logging.handlers.RotatingFileHandler(
        log_path / "application.log",
        maxBytes=100 * 1024 * 1024,  # 100MB
        backupCount=10,
        encoding="utf-8",
    )
    
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(
        logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    )
    
    # Add to root logger
    root_logger = logging.getLogger()
    root_logger.addHandler(file_handler)
    
    logger.info(f"File logging configured: {log_path / 'application.log'}")