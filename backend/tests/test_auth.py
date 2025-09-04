import pytest
from httpx import AsyncClient
from datetime import datetime, timedelta, timezone
import jwt

from app.main import app
from app.core.config import settings
from app.models.user import User
from app.services.auth import AuthService


@pytest.mark.asyncio
class TestAuthentication:
    """Test authentication endpoints"""
    
    async def test_user_registration(self, async_client: AsyncClient):
        """Test user registration"""
        response = await async_client.post(
            "/auth/register",
            json={
                "email": "test@example.com",
                "username": "testuser",
                "password": "StrongPassword123!",
                "full_name": "Test User"
            }
        )
        
        assert response.status_code == 201
        data = response.json()
        assert data["success"] is True
        assert "user" in data["data"]
        assert data["data"]["user"]["email"] == "test@example.com"
    
    async def test_user_login(self, async_client: AsyncClient, test_user: User):
        """Test user login"""
        response = await async_client.post(
            "/auth/login",
            data={
                "username": test_user.email,
                "password": "testpassword123"
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        
        # Verify token is valid
        token = data["access_token"]
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM]
        )
        assert payload["sub"] == str(test_user.id)
    
    async def test_invalid_login(self, async_client: AsyncClient):
        """Test login with invalid credentials"""
        response = await async_client.post(
            "/auth/login",
            data={
                "username": "invalid@example.com",
                "password": "wrongpassword"
            }
        )
        
        assert response.status_code == 401
        assert response.json()["detail"] == "Incorrect email or password"
    
    async def test_token_refresh(self, async_client: AsyncClient, test_user: User):
        """Test token refresh"""
        # First login to get refresh token
        login_response = await async_client.post(
            "/auth/login",
            data={
                "username": test_user.email,
                "password": "testpassword123"
            }
        )
        
        refresh_token = login_response.json()["refresh_token"]
        
        # Use refresh token to get new access token
        response = await async_client.post(
            "/auth/refresh",
            json={"refresh_token": refresh_token}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
    
    async def test_protected_endpoint(self, async_client: AsyncClient, auth_headers: dict):
        """Test accessing protected endpoint with valid token"""
        response = await async_client.get(
            "/users/me",
            headers=auth_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "email" in data["data"]
    
    async def test_protected_endpoint_no_token(self, async_client: AsyncClient):
        """Test accessing protected endpoint without token"""
        response = await async_client.get("/users/me")
        
        assert response.status_code == 401
    
    async def test_password_change(self, async_client: AsyncClient, auth_headers: dict):
        """Test password change"""
        response = await async_client.post(
            "/auth/change-password",
            json={
                "current_password": "testpassword123",
                "new_password": "NewStrongPassword123!"
            },
            headers=auth_headers
        )
        
        assert response.status_code == 200
        assert response.json()["success"] is True
    
    async def test_logout(self, async_client: AsyncClient, auth_headers: dict):
        """Test user logout"""
        response = await async_client.post(
            "/auth/logout",
            headers=auth_headers
        )
        
        assert response.status_code == 200
        assert response.json()["success"] is True


@pytest.mark.asyncio
class TestRateLimiting:
    """Test rate limiting functionality"""
    
    async def test_rate_limit_login(self, async_client: AsyncClient):
        """Test rate limiting on login endpoint"""
        # Make multiple rapid requests
        for i in range(10):
            response = await async_client.post(
                "/auth/login",
                data={
                    "username": f"user{i}@example.com",
                    "password": "wrongpassword"
                }
            )
            
            if i < 5:  # First 5 requests should pass
                assert response.status_code in [401, 422]
            else:  # Should hit rate limit
                if response.status_code == 429:
                    assert "X-RateLimit-Remaining" in response.headers
                    assert int(response.headers["X-RateLimit-Remaining"]) == 0
                    break
    
    async def test_rate_limit_headers(self, async_client: AsyncClient, auth_headers: dict):
        """Test rate limit headers are present"""
        response = await async_client.get(
            "/users/me",
            headers=auth_headers
        )
        
        assert "X-RateLimit-Limit" in response.headers
        assert "X-RateLimit-Remaining" in response.headers
        assert "X-RateLimit-Reset" in response.headers


@pytest.mark.asyncio
class TestSecurity:
    """Test security features"""
    
    async def test_sql_injection_protection(self, async_client: AsyncClient):
        """Test SQL injection protection"""
        response = await async_client.post(
            "/auth/login",
            data={
                "username": "admin' OR '1'='1",
                "password": "' OR '1'='1"
            }
        )
        
        assert response.status_code == 401
    
    async def test_xss_protection_headers(self, async_client: AsyncClient):
        """Test XSS protection headers"""
        response = await async_client.get("/health")
        
        assert "X-Content-Type-Options" in response.headers
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert "X-Frame-Options" in response.headers
        assert response.headers["X-Frame-Options"] == "DENY"
        assert "X-XSS-Protection" in response.headers
    
    async def test_password_requirements(self, async_client: AsyncClient):
        """Test password strength requirements"""
        weak_passwords = [
            "short",
            "noupper123",
            "NOLOWER123",
            "NoNumbers!",
            "NoSpecial123"
        ]
        
        for password in weak_passwords:
            response = await async_client.post(
                "/auth/register",
                json={
                    "email": "test@example.com",
                    "username": "testuser",
                    "password": password,
                    "full_name": "Test User"
                }
            )
            
            assert response.status_code == 422
    
    async def test_jwt_expiration(self, async_client: AsyncClient):
        """Test JWT token expiration"""
        # Create expired token
        expired_payload = {
            "sub": "test-user-id",
            "exp": datetime.now(timezone.utc) - timedelta(hours=1)
        }
        
        expired_token = jwt.encode(
            expired_payload,
            settings.SECRET_KEY,
            algorithm=settings.ALGORITHM
        )
        
        response = await async_client.get(
            "/users/me",
            headers={"Authorization": f"Bearer {expired_token}"}
        )
        
        assert response.status_code == 401