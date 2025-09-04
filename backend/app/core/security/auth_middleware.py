from typing import Optional, Dict, Any, Callable
from fastapi import HTTPException, status, Request, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
import jwt
from datetime import datetime, timezone
import time

from app.core.config import settings
from app.core.logging import logger
from app.core.security.rate_limiter import rate_limiter, RateLimit, RateLimitStrategy
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.models.user import User
from app.services.auth import AuthService


class SecurityMiddleware(BaseHTTPMiddleware):
    """Comprehensive security middleware"""
    
    def __init__(
        self,
        app,
        enable_rate_limiting: bool = True,
        enable_auth_logging: bool = True,
        enable_request_validation: bool = True
    ):
        super().__init__(app)
        self.enable_rate_limiting = enable_rate_limiting
        self.enable_auth_logging = enable_auth_logging
        self.enable_request_validation = enable_request_validation
        
        # Security headers
        self.security_headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "X-XSS-Protection": "1; mode=block",
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Permissions-Policy": "geolocation=(), microphone=(), camera=()"
        }
        
        # Exempt paths from rate limiting
        self.rate_limit_exempt_paths = {
            "/health",
            "/metrics",
            "/docs",
            "/redoc",
            "/openapi.json"
        }
        
        # Public paths that don't require authentication
        self.public_paths = {
            "/auth/login",
            "/auth/register",
            "/auth/refresh",
            "/health",
            "/docs",
            "/redoc",
            "/openapi.json"
        }
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Process request through security layers"""
        
        start_time = time.time()
        
        try:
            # 1. Add security headers to response
            response = await call_next(request)
            self._add_security_headers(response)
            
            # 2. Basic request validation
            if self.enable_request_validation:
                await self._validate_request(request)
            
            # 3. Rate limiting
            if self.enable_rate_limiting and request.url.path not in self.rate_limit_exempt_paths:
                rate_limit_result = await self._check_rate_limit(request)
                if not rate_limit_result.allowed:
                    return self._create_rate_limit_response(rate_limit_result)
                
                # Add rate limit headers
                response.headers["X-RateLimit-Limit"] = str(rate_limit_result.remaining + 1)
                response.headers["X-RateLimit-Remaining"] = str(rate_limit_result.remaining)
                response.headers["X-RateLimit-Reset"] = str(int(rate_limit_result.reset_time.timestamp()))
            
            # 4. Authentication and authorization
            if request.url.path not in self.public_paths:
                user = await self._authenticate_request(request)
                request.state.user = user
                
                # Log authentication
                if self.enable_auth_logging:
                    await self._log_auth_event(request, user, "success")
            
            # 5. Add performance metrics
            process_time = time.time() - start_time
            response.headers["X-Process-Time"] = str(process_time)
            
            return response
            
        except HTTPException:
            # Re-raise HTTP exceptions
            raise
        except Exception as e:
            logger.error(f"Security middleware error: {e}")
            
            # Log authentication failure
            if self.enable_auth_logging:
                await self._log_auth_event(request, None, "error", str(e))
            
            # Return generic error response
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "success": False,
                    "message": "보안 검증 중 오류가 발생했습니다",
                    "error": "security_middleware_error"
                }
            )
    
    def _add_security_headers(self, response: Response):
        """Add security headers to response"""
        
        for header, value in self.security_headers.items():
            response.headers[header] = value
        
        # Add CSP header for API responses
        if hasattr(response, 'media_type') and response.media_type == "application/json":
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; "
                "script-src 'self'; "
                "connect-src 'self'; "
                "img-src 'self' data:; "
                "style-src 'self' 'unsafe-inline'"
            )
    
    async def _validate_request(self, request: Request):
        """Basic request validation"""
        
        # Check content length
        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > 100 * 1024 * 1024:  # 100MB limit
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="요청 크기가 너무 큽니다"
            )
        
        # Check for suspicious patterns in URL
        suspicious_patterns = [
            "../", "..\\", "<script", "javascript:", "data:text/html",
            "vbscript:", "onload=", "onerror=", "eval(", "document.cookie"
        ]
        
        url_path = str(request.url.path).lower()
        for pattern in suspicious_patterns:
            if pattern in url_path:
                logger.warning(f"Suspicious URL pattern detected: {url_path}")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="잘못된 요청입니다"
                )
        
        # Check user agent
        user_agent = request.headers.get("user-agent", "")
        if len(user_agent) > 500 or not user_agent:
            logger.warning(f"Suspicious user agent: {user_agent[:100]}")
    
    async def _check_rate_limit(self, request: Request) -> Any:
        """Check rate limiting for request"""
        
        try:
            # Determine identifier (IP or user ID)
            identifier = self._get_client_identifier(request)
            
            # Determine user type for rate limiting
            user_type = "anonymous"
            if hasattr(request.state, "user") and request.state.user:
                user_type = getattr(request.state.user, "role", "free")
            
            # Get endpoint for rate limiting
            endpoint = request.url.path
            
            # Check rate limit
            return await rate_limiter.check_rate_limit(
                identifier=identifier,
                user_type=user_type,
                endpoint=endpoint
            )
            
        except Exception as e:
            logger.error(f"Rate limit check failed: {e}")
            # Allow request if rate limiting fails
            from app.core.security.rate_limiter import RateLimitResult
            return RateLimitResult(
                allowed=True,
                remaining=100,
                reset_time=datetime.now(timezone.utc)
            )
    
    def _get_client_identifier(self, request: Request) -> str:
        """Get client identifier for rate limiting"""
        
        # Try to get user ID from request state
        if hasattr(request.state, "user") and request.state.user:
            return f"user:{request.state.user.id}"
        
        # Fall back to IP address
        client_ip = request.headers.get("x-forwarded-for")
        if client_ip:
            # Take first IP in case of multiple
            client_ip = client_ip.split(",")[0].strip()
        else:
            client_ip = request.client.host if request.client else "unknown"
        
        return f"ip:{client_ip}"
    
    def _create_rate_limit_response(self, rate_limit_result) -> JSONResponse:
        """Create rate limit exceeded response"""
        
        headers = {
            "X-RateLimit-Limit": "0",
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": str(int(rate_limit_result.reset_time.timestamp()))
        }
        
        if rate_limit_result.retry_after:
            headers["Retry-After"] = str(rate_limit_result.retry_after)
        
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "success": False,
                "message": "요청 한도를 초과했습니다. 잠시 후 다시 시도해주세요.",
                "error": "rate_limit_exceeded",
                "retry_after": rate_limit_result.retry_after
            },
            headers=headers
        )
    
    async def _authenticate_request(self, request: Request) -> Optional[User]:
        """Authenticate request and return user"""
        
        # Get authorization header
        auth_header = request.headers.get("authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="인증이 필요합니다",
                headers={"WWW-Authenticate": "Bearer"}
            )
        
        # Extract token
        token = auth_header[7:]  # Remove "Bearer " prefix
        
        try:
            # Verify JWT token
            payload = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=[settings.ALGORITHM]
            )
            
            user_id = payload.get("sub")
            if not user_id:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="잘못된 토큰입니다"
                )
            
            # Check token expiration
            exp = payload.get("exp")
            if exp and datetime.fromtimestamp(exp, timezone.utc) < datetime.now(timezone.utc):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="토큰이 만료되었습니다"
                )
            
            # Create user object from token payload
            # In a real implementation, you might fetch from database
            user = User(
                id=user_id,
                email=payload.get("email"),
                username=payload.get("username"),
                is_active=payload.get("is_active", True),
                role=payload.get("role", "free")
            )
            
            return user
            
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="토큰이 만료되었습니다"
            )
        except jwt.JWTError as e:
            logger.warning(f"JWT validation failed: {e}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="잘못된 토큰입니다"
            )
        except Exception as e:
            logger.error(f"Authentication error: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="인증 처리 중 오류가 발생했습니다"
            )
    
    async def _log_auth_event(
        self,
        request: Request,
        user: Optional[User],
        event_type: str,
        error_msg: str = None
    ):
        """Log authentication events"""
        
        try:
            log_data = {
                "event_type": event_type,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "ip_address": self._get_client_identifier(request),
                "user_agent": request.headers.get("user-agent", ""),
                "path": request.url.path,
                "method": request.method
            }
            
            if user:
                log_data.update({
                    "user_id": user.id,
                    "user_email": user.email,
                    "user_role": getattr(user, "role", "unknown")
                })
            
            if error_msg:
                log_data["error"] = error_msg
            
            # Log based on event type
            if event_type == "success":
                logger.info(f"Auth success: {log_data}")
            elif event_type == "error":
                logger.error(f"Auth error: {log_data}")
            else:
                logger.warning(f"Auth event: {log_data}")
                
        except Exception as e:
            logger.error(f"Failed to log auth event: {e}")


class JWTBearer(HTTPBearer):
    """Custom JWT Bearer authentication"""
    
    def __init__(self, auto_error: bool = True):
        super(JWTBearer, self).__init__(auto_error=auto_error)
    
    async def __call__(self, request: Request) -> Optional[str]:
        credentials: HTTPAuthorizationCredentials = await super(JWTBearer, self).__call__(request)
        
        if credentials:
            if not credentials.scheme == "Bearer":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="잘못된 인증 방식입니다"
                )
            
            if not self.verify_jwt(credentials.credentials):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="잘못된 토큰입니다"
                )
            
            return credentials.credentials
        else:
            if self.auto_error:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="인증이 필요합니다"
                )
            return None
    
    def verify_jwt(self, token: str) -> bool:
        """Verify JWT token"""
        try:
            payload = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=[settings.ALGORITHM]
            )
            return payload is not None
        except jwt.JWTError:
            return False


# Global JWT bearer instance
jwt_bearer = JWTBearer()