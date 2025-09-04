from datetime import timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import (
    InvalidCredentialsError,
    AuthenticationError,
    ResourceAlreadyExistsError,
    ValidationError
)
from app.core.logging import logger, audit_logger
from app.services.auth import AuthService
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
    RefreshTokenRequest,
    RefreshTokenResponse,
    ChangePasswordRequest,
    PasswordResetRequest,
    PasswordResetConfirm,
    EmailVerificationRequest,
    EmailVerificationConfirm,
    LogoutRequest,
    ValidateSessionRequest,
    ValidateSessionResponse,
    Token
)
from app.schemas.user import UserResponse
from app.schemas.common import BaseResponse, create_success_response, create_error_response
from app.api.dependencies import get_current_user, get_current_active_user, rate_limit_auth, get_request_info


router = APIRouter()
security = HTTPBearer()


@router.post("/login", response_model=LoginResponse, dependencies=[Depends(rate_limit_auth)])
async def login(
    login_data: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """User login"""
    try:
        auth_service = AuthService(db)
        request_info = await get_request_info(request)
        
        # Authenticate user
        user = await auth_service.authenticate_user(
            login_data.email,
            login_data.password
        )
        
        if not user:
            audit_logger.log_security_event(
                event_type="failed_login_attempt",
                ip_address=request_info["ip_address"],
                details={
                    "email": login_data.email,
                    "user_agent": request_info["user_agent"]
                }
            )
            raise InvalidCredentialsError("이메일 또는 비밀번호가 올바르지 않습니다")
        
        # Create tokens
        access_token = auth_service.create_access_token(
            data={
                "sub": user.id,
                "email": user.email,
                "is_superuser": user.is_superuser
            }
        )
        
        refresh_token = auth_service.create_refresh_token(
            data={"sub": user.id, "type": "refresh"}
        )
        
        token_data = Token(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )
        
        # Log successful login
        audit_logger.log_user_action(
            user_id=user.id,
            action="successful_login",
            ip_address=request_info["ip_address"],
            user_agent=request_info["user_agent"]
        )
        
        return LoginResponse(
            success=True,
            message="로그인이 완료되었습니다",
            data=token_data,
            user=UserResponse.model_validate(user)
        )
        
    except InvalidCredentialsError as e:
        logger.warning(f"Login failed for {login_data.email}: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Login error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="로그인 처리 중 오류가 발생했습니다"
        )


@router.post("/register", response_model=RegisterResponse, dependencies=[Depends(rate_limit_auth)])
async def register(
    register_data: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """User registration"""
    try:
        auth_service = AuthService(db)
        request_info = await get_request_info(request)
        
        # Create user
        user = await auth_service.create_user(
            username=register_data.username,
            email=register_data.email,
            password=register_data.password,
            display_name=register_data.display_name
        )
        
        # Create tokens
        access_token = auth_service.create_access_token(
            data={
                "sub": user.id,
                "email": user.email,
                "is_superuser": user.is_superuser
            }
        )
        
        refresh_token = auth_service.create_refresh_token(
            data={"sub": user.id, "type": "refresh"}
        )
        
        token_data = Token(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )
        
        # Log registration
        audit_logger.log_user_action(
            user_id=user.id,
            action="user_registration",
            ip_address=request_info["ip_address"],
            user_agent=request_info["user_agent"],
            details={
                "username": register_data.username,
                "email": register_data.email
            }
        )
        
        return RegisterResponse(
            success=True,
            message="회원가입이 완료되었습니다",
            data=token_data,
            user=UserResponse.model_validate(user)
        )
        
    except ResourceAlreadyExistsError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e)
        )
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Registration error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="회원가입 처리 중 오류가 발생했습니다"
        )


@router.post("/refresh", response_model=RefreshTokenResponse)
async def refresh_access_token(
    refresh_data: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db)
):
    """Refresh access token"""
    try:
        auth_service = AuthService(db)
        
        # Decode refresh token
        token_data = auth_service.decode_token(refresh_data.refresh_token)
        
        # Get user
        user = await auth_service.get_user_by_id(token_data.user_id)
        if not user or not user.is_active:
            raise AuthenticationError("Invalid refresh token")
        
        # Create new tokens
        access_token = auth_service.create_access_token(
            data={
                "sub": user.id,
                "email": user.email,
                "is_superuser": user.is_superuser
            }
        )
        
        refresh_token = auth_service.create_refresh_token(
            data={"sub": user.id, "type": "refresh"}
        )
        
        token_data = Token(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )
        
        return RefreshTokenResponse(
            success=True,
            message="토큰이 갱신되었습니다",
            data=token_data
        )
        
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token"
        )
    except Exception as e:
        logger.error(f"Token refresh error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="토큰 갱신 중 오류가 발생했습니다"
        )


@router.post("/logout", response_model=BaseResponse)
async def logout(
    current_user=Depends(get_current_active_user),
    request: Request = None
):
    """User logout"""
    try:
        request_info = await get_request_info(request) if request else {}
        
        # Log logout
        audit_logger.log_user_action(
            user_id=current_user.id,
            action="logout",
            ip_address=request_info.get("ip_address"),
            user_agent=request_info.get("user_agent")
        )
        
        return BaseResponse(
            success=True,
            message="로그아웃되었습니다"
        )
        
    except Exception as e:
        logger.error(f"Logout error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="로그아웃 처리 중 오류가 발생했습니다"
        )


@router.post("/change-password", response_model=BaseResponse)
async def change_password(
    password_data: ChangePasswordRequest,
    current_user=Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Change user password"""
    try:
        auth_service = AuthService(db)
        
        await auth_service.change_password(
            user_id=current_user.id,
            current_password=password_data.current_password,
            new_password=password_data.new_password
        )
        
        return BaseResponse(
            success=True,
            message="비밀번호가 변경되었습니다"
        )
        
    except InvalidCredentialsError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Password change error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="비밀번호 변경 중 오류가 발생했습니다"
        )


@router.post("/password-reset/request", response_model=BaseResponse, dependencies=[Depends(rate_limit_auth)])
async def request_password_reset(
    reset_data: PasswordResetRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Request password reset"""
    try:
        auth_service = AuthService(db)
        request_info = await get_request_info(request)
        
        # Create reset token (always returns success for security)
        token = await auth_service.create_password_reset_token(reset_data.email)
        
        # TODO: Send email with reset token
        # await send_password_reset_email(reset_data.email, token)
        
        # Log request
        audit_logger.log_security_event(
            event_type="password_reset_requested",
            ip_address=request_info["ip_address"],
            details={"email": reset_data.email}
        )
        
        return BaseResponse(
            success=True,
            message="비밀번호 재설정 이메일이 전송되었습니다"
        )
        
    except Exception as e:
        logger.error(f"Password reset request error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="비밀번호 재설정 요청 처리 중 오류가 발생했습니다"
        )


@router.post("/password-reset/confirm", response_model=BaseResponse)
async def confirm_password_reset(
    reset_data: PasswordResetConfirm,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Confirm password reset with token"""
    try:
        auth_service = AuthService(db)
        request_info = await get_request_info(request)
        
        await auth_service.reset_password_with_token(
            token=reset_data.token,
            new_password=reset_data.new_password
        )
        
        # Log successful reset
        audit_logger.log_security_event(
            event_type="password_reset_completed",
            ip_address=request_info["ip_address"]
        )
        
        return BaseResponse(
            success=True,
            message="비밀번호가 재설정되었습니다"
        )
        
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token"
        )
    except Exception as e:
        logger.error(f"Password reset confirm error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="비밀번호 재설정 처리 중 오류가 발생했습니다"
        )


@router.post("/verify-email/request", response_model=BaseResponse)
async def request_email_verification(
    current_user=Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Request email verification"""
    try:
        if current_user.is_verified:
            return BaseResponse(
                success=True,
                message="이메일이 이미 인증되었습니다"
            )
        
        auth_service = AuthService(db)
        token = await auth_service.create_email_verification_token(current_user.id)
        
        # TODO: Send verification email
        # await send_verification_email(current_user.email, token)
        
        return BaseResponse(
            success=True,
            message="인증 이메일이 전송되었습니다"
        )
        
    except Exception as e:
        logger.error(f"Email verification request error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="이메일 인증 요청 처리 중 오류가 발생했습니다"
        )


@router.post("/verify-email/confirm", response_model=BaseResponse)
async def confirm_email_verification(
    verify_data: EmailVerificationConfirm,
    db: AsyncSession = Depends(get_db)
):
    """Confirm email verification with token"""
    try:
        auth_service = AuthService(db)
        
        await auth_service.verify_email_with_token(verify_data.token)
        
        return BaseResponse(
            success=True,
            message="이메일이 인증되었습니다"
        )
        
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token"
        )
    except Exception as e:
        logger.error(f"Email verification error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="이메일 인증 처리 중 오류가 발생했습니다"
        )


@router.get("/validate", response_model=ValidateSessionResponse)
async def validate_session(
    current_user=Depends(get_current_active_user)
):
    """Validate current session"""
    try:
        return ValidateSessionResponse(
            success=True,
            is_valid=True,
            user=UserResponse.model_validate(current_user),
            message="세션이 유효합니다"
        )
        
    except Exception as e:
        logger.error(f"Session validation error: {e}")
        return ValidateSessionResponse(
            success=False,
            is_valid=False,
            message="세션이 유효하지 않습니다"
        )


@router.get("/profile", response_model=UserResponse)
async def get_profile(
    current_user=Depends(get_current_active_user)
):
    """Get current user profile"""
    return UserResponse.model_validate(current_user)