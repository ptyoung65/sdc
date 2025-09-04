from typing import Optional
from datetime import datetime, timedelta, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from passlib.context import CryptContext
from jose import JWTError, jwt

from app.core.config import settings
from app.core.exceptions import (
    InvalidCredentialsError,
    AuthenticationError,
    ResourceNotFoundError,
    ResourceAlreadyExistsError,
    ValidationError
)
from app.models.user import User
from app.schemas.auth import TokenData
from app.core.logging import logger, audit_logger


class AuthService:
    """Authentication and authorization service"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
        self.pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
    
    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """Verify a password against its hash"""
        return self.pwd_context.verify(plain_password, hashed_password)
    
    def get_password_hash(self, password: str) -> str:
        """Generate password hash"""
        return self.pwd_context.hash(password)
    
    def create_access_token(self, data: dict, expires_delta: Optional[timedelta] = None) -> str:
        """Create JWT access token"""
        to_encode = data.copy()
        
        if expires_delta:
            expire = datetime.now(timezone.utc) + expires_delta
        else:
            expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        
        to_encode.update({"exp": expire})
        
        encoded_jwt = jwt.encode(
            to_encode, 
            settings.SECRET_KEY, 
            algorithm=settings.ALGORITHM
        )
        
        return encoded_jwt
    
    def create_refresh_token(self, data: dict) -> str:
        """Create JWT refresh token"""
        to_encode = data.copy()
        expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
        to_encode.update({"exp": expire})
        
        encoded_jwt = jwt.encode(
            to_encode,
            settings.SECRET_KEY,
            algorithm=settings.ALGORITHM
        )
        
        return encoded_jwt
    
    def decode_token(self, token: str) -> TokenData:
        """Decode and validate JWT token"""
        try:
            payload = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=[settings.ALGORITHM]
            )
            
            user_id: str = payload.get("sub")
            if user_id is None:
                raise AuthenticationError("Invalid token")
            
            return TokenData(
                user_id=user_id,
                email=payload.get("email", ""),
                is_superuser=payload.get("is_superuser", False),
                exp=payload.get("exp")
            )
            
        except JWTError as e:
            logger.error(f"JWT decode error: {e}")
            raise AuthenticationError("Invalid token")
    
    async def get_user_by_id(self, user_id: str) -> Optional[User]:
        """Get user by ID"""
        stmt = select(User).where(
            User.id == user_id,
            User.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_user_by_email(self, email: str) -> Optional[User]:
        """Get user by email"""
        stmt = select(User).where(
            User.email == email,
            User.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_user_by_username(self, username: str) -> Optional[User]:
        """Get user by username"""
        stmt = select(User).where(
            User.username == username,
            User.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def authenticate_user(self, email: str, password: str) -> Optional[User]:
        """Authenticate user with email and password"""
        user = await self.get_user_by_email(email)
        
        if not user:
            audit_logger.log_security_event(
                event_type="failed_login_attempt",
                details={"email": email, "reason": "user_not_found"}
            )
            return None
        
        # Check if account is locked
        if user.is_locked:
            audit_logger.log_security_event(
                event_type="login_attempt_locked_account",
                user_id=user.id,
                details={"email": email}
            )
            return None
        
        # Verify password
        if not self.verify_password(password, user.hashed_password):
            # Increment failed login attempts
            user.increment_failed_login()
            await self.db.commit()
            
            audit_logger.log_security_event(
                event_type="failed_login_attempt",
                user_id=user.id,
                details={
                    "email": email,
                    "reason": "invalid_password",
                    "failed_attempts": user.failed_login_attempts
                }
            )
            return None
        
        # Check if account is active
        if not user.is_active:
            audit_logger.log_security_event(
                event_type="login_attempt_inactive_account",
                user_id=user.id,
                details={"email": email}
            )
            return None
        
        # Successful authentication
        user.update_last_login()
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user.id,
            action="login",
            details={"email": email}
        )
        
        return user
    
    async def create_user(
        self,
        username: str,
        email: str,
        password: str,
        display_name: Optional[str] = None
    ) -> User:
        """Create a new user"""
        
        # Check if user already exists
        existing_user = await self.get_user_by_email(email)
        if existing_user:
            raise ResourceAlreadyExistsError("User", email)
        
        existing_username = await self.get_user_by_username(username)
        if existing_username:
            raise ResourceAlreadyExistsError("Username", username)
        
        # Create new user
        user = User(
            username=username,
            email=email,
            hashed_password=self.get_password_hash(password),
            display_name=display_name or username,
            is_active=True,
            is_verified=False,
            is_superuser=False
        )
        
        self.db.add(user)
        await self.db.commit()
        await self.db.refresh(user)
        
        audit_logger.log_user_action(
            user_id=user.id,
            action="register",
            details={"email": email, "username": username}
        )
        
        return user
    
    async def change_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str
    ) -> bool:
        """Change user password"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        # Verify current password
        if not self.verify_password(current_password, user.hashed_password):
            raise InvalidCredentialsError("Current password is incorrect")
        
        # Update password
        user.hashed_password = self.get_password_hash(new_password)
        user.reset_password_changed()
        
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user.id,
            action="change_password"
        )
        
        return True
    
    async def verify_email(self, user_id: str) -> bool:
        """Mark user email as verified"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        user.verify_email()
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user.id,
            action="verify_email"
        )
        
        return True
    
    async def deactivate_user(self, user_id: str) -> bool:
        """Deactivate user account"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        user.deactivate()
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user.id,
            action="deactivate_account"
        )
        
        return True
    
    async def activate_user(self, user_id: str) -> bool:
        """Activate user account"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        user.activate()
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user.id,
            action="activate_account"
        )
        
        return True
    
    async def delete_user(self, user_id: str, soft_delete: bool = True) -> bool:
        """Delete user account"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        if soft_delete:
            user.soft_delete()
        else:
            await self.db.delete(user)
        
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user.id,
            action="delete_account",
            details={"soft_delete": soft_delete}
        )
        
        return True
    
    async def create_password_reset_token(self, email: str) -> str:
        """Create password reset token"""
        user = await self.get_user_by_email(email)
        if not user:
            # Don't reveal if email exists or not
            logger.info(f"Password reset requested for non-existent email: {email}")
            return ""
        
        # Create reset token
        token_data = {
            "sub": user.id,
            "type": "password_reset",
            "email": email
        }
        
        # Token expires in 1 hour
        token = self.create_access_token(
            token_data,
            expires_delta=timedelta(hours=1)
        )
        
        audit_logger.log_user_action(
            user_id=user.id,
            action="request_password_reset"
        )
        
        return token
    
    async def reset_password_with_token(self, token: str, new_password: str) -> bool:
        """Reset password using token"""
        try:
            token_data = self.decode_token(token)
            
            # Verify token type
            payload = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=[settings.ALGORITHM]
            )
            
            if payload.get("type") != "password_reset":
                raise AuthenticationError("Invalid token type")
            
            user = await self.get_user_by_id(token_data.user_id)
            if not user:
                raise ResourceNotFoundError("User", token_data.user_id)
            
            # Update password
            user.hashed_password = self.get_password_hash(new_password)
            user.reset_password_changed()
            
            await self.db.commit()
            
            audit_logger.log_user_action(
                user_id=user.id,
                action="reset_password"
            )
            
            return True
            
        except JWTError:
            raise AuthenticationError("Invalid or expired token")
    
    async def create_email_verification_token(self, user_id: str) -> str:
        """Create email verification token"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        token_data = {
            "sub": user.id,
            "type": "email_verification",
            "email": user.email
        }
        
        # Token expires in 24 hours
        token = self.create_access_token(
            token_data,
            expires_delta=timedelta(hours=24)
        )
        
        return token
    
    async def verify_email_with_token(self, token: str) -> bool:
        """Verify email using token"""
        try:
            token_data = self.decode_token(token)
            
            # Verify token type
            payload = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=[settings.ALGORITHM]
            )
            
            if payload.get("type") != "email_verification":
                raise AuthenticationError("Invalid token type")
            
            return await self.verify_email(token_data.user_id)
            
        except JWTError:
            raise AuthenticationError("Invalid or expired token")
    
    async def validate_session(self, token: str) -> bool:
        """Validate if session token is valid"""
        try:
            token_data = self.decode_token(token)
            user = await self.get_user_by_id(token_data.user_id)
            
            return user is not None and user.is_active
            
        except (JWTError, AuthenticationError):
            return False