import time
import uuid
from typing import Callable, Dict, Optional
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response, JSONResponse
from starlette.status import HTTP_429_TOO_MANY_REQUESTS, HTTP_500_INTERNAL_SERVER_ERROR
import redis.asyncio as redis

from app.core.config import settings
from app.core.logging import logger, set_request_context, clear_request_context, audit_logger
from app.core.database import get_redis


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Add unique request ID to each request for tracing"""
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Generate or extract request ID
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        
        # Set request context for logging
        set_request_context(request_id)
        
        # Add request ID to request state
        request.state.request_id = request_id
        
        try:
            response = await call_next(request)
            
            # Add request ID to response headers
            response.headers["X-Request-ID"] = request_id
            
            return response
        
        finally:
            clear_request_context()


class LoggingMiddleware(BaseHTTPMiddleware):
    """Log HTTP requests and responses"""
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start_time = time.time()
        
        # Extract request information
        client_ip = self._get_client_ip(request)
        user_agent = request.headers.get("user-agent", "")
        method = request.method
        path = request.url.path
        query_params = str(request.url.query) if request.url.query else None
        
        # Log request start
        logger.info(
            "Request started",
            method=method,
            path=path,
            query_params=query_params,
            client_ip=client_ip,
            user_agent=user_agent,
        )
        
        try:
            response = await call_next(request)
            
            # Calculate request duration
            duration = time.time() - start_time
            
            # Log request completion
            logger.info(
                "Request completed",
                method=method,
                path=path,
                status_code=response.status_code,
                duration=f"{duration:.3f}s",
                client_ip=client_ip,
            )
            
            # Log slow requests
            if duration > 2.0:  # Log requests taking more than 2 seconds
                logger.warning(
                    "Slow request detected",
                    method=method,
                    path=path,
                    duration=f"{duration:.3f}s",
                    status_code=response.status_code,
                )
            
            return response
            
        except Exception as exc:
            duration = time.time() - start_time
            
            logger.error(
                "Request failed",
                method=method,
                path=path,
                duration=f"{duration:.3f}s",
                error=str(exc),
                error_type=type(exc).__name__,
                client_ip=client_ip,
            )
            
            # Create error response
            return JSONResponse(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "error": {
                        "code": "INTERNAL_SERVER_ERROR",
                        "message": "Internal server error occurred",
                        "timestamp": time.time(),
                    }
                }
            )
    
    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP address from request"""
        # Check for forwarded headers (when behind proxy/load balancer)
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            # Take the first IP if multiple are present
            return forwarded_for.split(",")[0].strip()
        
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip
        
        # Fallback to direct client IP
        if request.client:
            return request.client.host
        
        return "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limiting middleware using Redis"""
    
    def __init__(self, app, calls_per_minute: int = None, burst_limit: int = None):
        super().__init__(app)
        self.calls_per_minute = calls_per_minute or settings.RATE_LIMIT_PER_MINUTE
        self.burst_limit = burst_limit or settings.RATE_LIMIT_BURST
        self.window_size = 60  # 1 minute window
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if not settings.RATE_LIMIT_ENABLED:
            return await call_next(request)
        
        # Skip rate limiting for health checks and static files
        if self._should_skip_rate_limit(request.url.path):
            return await call_next(request)
        
        # Get client identifier
        client_id = self._get_client_identifier(request)
        
        try:
            # Check rate limit
            allowed, remaining, reset_time = await self._check_rate_limit(client_id)
            
            if not allowed:
                logger.warning(
                    "Rate limit exceeded",
                    client_id=client_id,
                    path=request.url.path,
                    remaining=remaining,
                )
                
                # Log security event for potential abuse
                audit_logger.log_security_event(
                    event_type="rate_limit_exceeded",
                    ip_address=self._get_client_ip(request),
                    details={
                        "client_id": client_id,
                        "path": request.url.path,
                        "calls_per_minute": self.calls_per_minute,
                    },
                    severity="warning",
                )
                
                return JSONResponse(
                    status_code=HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Rate limit exceeded. Please try again later.",
                            "details": {
                                "remaining": remaining,
                                "reset_time": reset_time,
                                "limit": self.calls_per_minute,
                            },
                            "timestamp": time.time(),
                        }
                    },
                    headers={
                        "X-RateLimit-Limit": str(self.calls_per_minute),
                        "X-RateLimit-Remaining": str(remaining),
                        "X-RateLimit-Reset": str(reset_time),
                        "Retry-After": str(int(reset_time - time.time())),
                    }
                )
            
            # Process request
            response = await call_next(request)
            
            # Add rate limit headers to response
            response.headers["X-RateLimit-Limit"] = str(self.calls_per_minute)
            response.headers["X-RateLimit-Remaining"] = str(remaining - 1)
            response.headers["X-RateLimit-Reset"] = str(reset_time)
            
            return response
            
        except Exception as e:
            logger.error(f"Rate limiting error: {e}")
            # On rate limiting error, allow the request through
            return await call_next(request)
    
    async def _check_rate_limit(self, client_id: str) -> tuple[bool, int, float]:
        """Check if client is within rate limits"""
        try:
            redis_client = await get_redis()
            current_time = time.time()
            
            # Use sliding window log algorithm
            key = f"rate_limit:{client_id}"
            
            # Remove expired entries
            await redis_client.zremrangebyscore(key, 0, current_time - self.window_size)
            
            # Count current requests in window
            current_requests = await redis_client.zcard(key)
            
            # Calculate reset time (start of next window)
            reset_time = current_time + self.window_size
            
            if current_requests >= self.calls_per_minute:
                remaining = 0
                return False, remaining, reset_time
            
            # Add current request
            await redis_client.zadd(key, {str(uuid.uuid4()): current_time})
            
            # Set expiry for the key
            await redis_client.expire(key, self.window_size)
            
            remaining = self.calls_per_minute - current_requests - 1
            return True, remaining, reset_time
            
        except Exception as e:
            logger.error(f"Redis rate limiting error: {e}")
            # On Redis error, allow request through
            return True, self.calls_per_minute, time.time() + self.window_size
    
    def _get_client_identifier(self, request: Request) -> str:
        """Get unique identifier for the client"""
        # Try to get user ID from request state (set by auth middleware)
        if hasattr(request.state, 'user') and request.state.user:
            return f"user:{request.state.user.id}"
        
        # Fallback to IP address
        client_ip = self._get_client_ip(request)
        return f"ip:{client_ip}"
    
    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP address from request"""
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
        
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip
        
        if request.client:
            return request.client.host
        
        return "unknown"
    
    def _should_skip_rate_limit(self, path: str) -> bool:
        """Check if path should be exempt from rate limiting"""
        exempt_paths = [
            "/health",
            "/metrics",
            "/docs",
            "/redoc",
            "/openapi.json",
        ]
        
        return any(path.startswith(exempt_path) for exempt_path in exempt_paths)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to responses"""
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        
        # Security headers
        security_headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "X-XSS-Protection": "1; mode=block",
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Content-Security-Policy": (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https:; "
                "font-src 'self' data:; "
                "connect-src 'self' ws: wss:; "
                "frame-ancestors 'none'"
            ),
        }
        
        # Add security headers to response
        for header, value in security_headers.items():
            response.headers[header] = value
        
        # Remove server header to avoid information disclosure
        if "server" in response.headers:
            del response.headers["server"]
        
        return response


class CORSMiddleware(BaseHTTPMiddleware):
    """Custom CORS middleware with enhanced logging"""
    
    def __init__(
        self,
        app,
        allow_origins: list = None,
        allow_methods: list = None,
        allow_headers: list = None,
        allow_credentials: bool = False,
    ):
        super().__init__(app)
        self.allow_origins = allow_origins or ["*"]
        self.allow_methods = allow_methods or ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
        self.allow_headers = allow_headers or ["*"]
        self.allow_credentials = allow_credentials
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        origin = request.headers.get("origin")
        
        # Handle preflight requests
        if request.method == "OPTIONS":
            response = Response()
            
            # Set CORS headers for preflight
            self._set_cors_headers(response, origin)
            
            return response
        
        # Process actual request
        response = await call_next(request)
        
        # Set CORS headers
        self._set_cors_headers(response, origin)
        
        return response
    
    def _set_cors_headers(self, response: Response, origin: Optional[str] = None):
        """Set CORS headers on response"""
        # Check if origin is allowed
        if origin and (self.allow_origins == ["*"] or origin in self.allow_origins):
            response.headers["Access-Control-Allow-Origin"] = origin
        elif self.allow_origins == ["*"]:
            response.headers["Access-Control-Allow-Origin"] = "*"
        
        # Set other CORS headers
        response.headers["Access-Control-Allow-Methods"] = ", ".join(self.allow_methods)
        response.headers["Access-Control-Allow-Headers"] = ", ".join(self.allow_headers)
        
        if self.allow_credentials:
            response.headers["Access-Control-Allow-Credentials"] = "true"


class CompressionMiddleware(BaseHTTPMiddleware):
    """Response compression middleware"""
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        
        # Check if client accepts compression
        accept_encoding = request.headers.get("accept-encoding", "")
        
        if "gzip" not in accept_encoding:
            return response
        
        # Skip compression for small responses or non-compressible content
        content_type = response.headers.get("content-type", "")
        content_length = response.headers.get("content-length")
        
        if content_length and int(content_length) < 1024:  # Skip files smaller than 1KB
            return response
        
        # Skip compression for already compressed content
        if any(ct in content_type.lower() for ct in ["image/", "video/", "audio/", "application/zip"]):
            return response
        
        # Apply gzip compression for text-based content
        if any(ct in content_type.lower() for ct in ["text/", "application/json", "application/xml"]):
            import gzip
            
            # Get response content
            body = b""
            async for chunk in response.body_iterator:
                body += chunk
            
            # Compress content
            compressed_body = gzip.compress(body)
            
            # Update headers
            response.headers["content-encoding"] = "gzip"
            response.headers["content-length"] = str(len(compressed_body))
            response.headers["vary"] = "Accept-Encoding"
            
            # Create new response with compressed content
            from starlette.responses import Response as StarletteResponse
            return StarletteResponse(
                content=compressed_body,
                status_code=response.status_code,
                headers=response.headers,
                media_type=content_type,
            )
        
        return response