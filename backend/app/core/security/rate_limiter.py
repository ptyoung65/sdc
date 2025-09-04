from typing import Optional, Dict, Any
from datetime import datetime, timedelta, timezone
import asyncio
from dataclasses import dataclass
from enum import Enum
import redis.asyncio as redis
import json

from app.core.config import settings
from app.core.logging import logger


class RateLimitStrategy(str, Enum):
    """Rate limiting strategies"""
    TOKEN_BUCKET = "token_bucket"
    SLIDING_WINDOW = "sliding_window"
    FIXED_WINDOW = "fixed_window"


@dataclass
class RateLimit:
    """Rate limit configuration"""
    requests_per_minute: int = 60
    requests_per_hour: int = 1000
    requests_per_day: int = 10000
    burst_allowance: int = 10
    strategy: RateLimitStrategy = RateLimitStrategy.TOKEN_BUCKET


@dataclass
class RateLimitResult:
    """Rate limit check result"""
    allowed: bool
    remaining: int
    reset_time: datetime
    retry_after: Optional[int] = None
    metadata: Dict[str, Any] = None


class RateLimiter:
    """Advanced rate limiter with multiple strategies"""
    
    def __init__(self, redis_url: str = None):
        self.redis_url = redis_url or settings.REDIS_URL
        self.redis_client: Optional[redis.Redis] = None
        self.fallback_cache: Dict[str, Dict[str, Any]] = {}
        
        # Default rate limits by user type
        self.default_limits = {
            "anonymous": RateLimit(
                requests_per_minute=20,
                requests_per_hour=200,
                requests_per_day=1000
            ),
            "free": RateLimit(
                requests_per_minute=60,
                requests_per_hour=1000,
                requests_per_day=5000
            ),
            "premium": RateLimit(
                requests_per_minute=200,
                requests_per_hour=5000,
                requests_per_day=20000,
                burst_allowance=50
            ),
            "admin": RateLimit(
                requests_per_minute=1000,
                requests_per_hour=20000,
                requests_per_day=100000,
                burst_allowance=200
            )
        }
    
    async def initialize(self):
        """Initialize Redis connection"""
        try:
            if self.redis_url:
                self.redis_client = redis.from_url(
                    self.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=5,
                    socket_timeout=5,
                    retry_on_timeout=True
                )
                
                # Test connection
                await self.redis_client.ping()
                logger.info("Rate limiter Redis connection established")
            else:
                logger.warning("No Redis URL provided, using in-memory fallback")
                
        except Exception as e:
            logger.error(f"Failed to initialize Redis for rate limiter: {e}")
            self.redis_client = None
    
    async def check_rate_limit(
        self,
        identifier: str,
        user_type: str = "free",
        endpoint: str = "default",
        custom_limit: Optional[RateLimit] = None
    ) -> RateLimitResult:
        """Check if request is within rate limits"""
        
        try:
            # Get rate limit configuration
            rate_limit = custom_limit or self.default_limits.get(user_type, self.default_limits["free"])
            
            # Create composite key
            key_base = f"rate_limit:{identifier}:{endpoint}"
            
            if rate_limit.strategy == RateLimitStrategy.TOKEN_BUCKET:
                return await self._check_token_bucket(key_base, rate_limit)
            elif rate_limit.strategy == RateLimitStrategy.SLIDING_WINDOW:
                return await self._check_sliding_window(key_base, rate_limit)
            else:  # FIXED_WINDOW
                return await self._check_fixed_window(key_base, rate_limit)
                
        except Exception as e:
            logger.error(f"Rate limit check failed: {e}")
            # Fail open - allow request but log error
            return RateLimitResult(
                allowed=True,
                remaining=0,
                reset_time=datetime.now(timezone.utc) + timedelta(minutes=1),
                metadata={"error": "rate_limit_check_failed", "fallback": True}
            )
    
    async def _check_token_bucket(
        self,
        key_base: str,
        rate_limit: RateLimit
    ) -> RateLimitResult:
        """Token bucket rate limiting"""
        
        now = datetime.now(timezone.utc)
        bucket_key = f"{key_base}:bucket"
        
        if self.redis_client:
            return await self._redis_token_bucket(bucket_key, rate_limit, now)
        else:
            return await self._memory_token_bucket(bucket_key, rate_limit, now)
    
    async def _redis_token_bucket(
        self,
        bucket_key: str,
        rate_limit: RateLimit,
        now: datetime
    ) -> RateLimitResult:
        """Redis-based token bucket implementation"""
        
        # Lua script for atomic token bucket operations
        lua_script = """
        local key = KEYS[1]
        local capacity = tonumber(ARGV[1])
        local refill_rate = tonumber(ARGV[2])
        local refill_period = tonumber(ARGV[3])
        local now = tonumber(ARGV[4])
        local burst = tonumber(ARGV[5])
        
        local bucket = redis.call('HMGET', key, 'tokens', 'last_refill')
        local tokens = tonumber(bucket[1]) or capacity
        local last_refill = tonumber(bucket[2]) or now
        
        -- Calculate tokens to add
        local time_passed = now - last_refill
        local tokens_to_add = math.floor(time_passed / refill_period * refill_rate)
        tokens = math.min(capacity + burst, tokens + tokens_to_add)
        
        -- Check if request can be served
        if tokens >= 1 then
            tokens = tokens - 1
            redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
            redis.call('EXPIRE', key, 3600)
            return {1, tokens, now + math.ceil((1 - (tokens % 1)) * refill_period / refill_rate)}
        else
            redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
            redis.call('EXPIRE', key, 3600)
            local retry_after = math.ceil((1 - tokens) * refill_period / refill_rate)
            return {0, tokens, now + retry_after, retry_after}
        end
        """
        
        try:
            # Calculate refill rate (tokens per second for minute-based limit)
            refill_rate = rate_limit.requests_per_minute / 60.0
            refill_period = 1.0  # 1 second
            capacity = rate_limit.requests_per_minute
            burst = rate_limit.burst_allowance
            
            result = await self.redis_client.eval(
                lua_script,
                1,
                bucket_key,
                capacity,
                refill_rate,
                refill_period,
                now.timestamp(),
                burst
            )
            
            allowed = bool(result[0])
            remaining = int(result[1])
            reset_timestamp = result[2]
            retry_after = result[3] if len(result) > 3 else None
            
            return RateLimitResult(
                allowed=allowed,
                remaining=max(0, remaining),
                reset_time=datetime.fromtimestamp(reset_timestamp, timezone.utc),
                retry_after=retry_after,
                metadata={
                    "strategy": "token_bucket",
                    "capacity": capacity,
                    "refill_rate": refill_rate
                }
            )
            
        except Exception as e:
            logger.error(f"Redis token bucket failed: {e}")
            # Fallback to memory-based
            return await self._memory_token_bucket(bucket_key, rate_limit, now)
    
    async def _memory_token_bucket(
        self,
        bucket_key: str,
        rate_limit: RateLimit,
        now: datetime
    ) -> RateLimitResult:
        """Memory-based token bucket fallback"""
        
        if bucket_key not in self.fallback_cache:
            self.fallback_cache[bucket_key] = {
                "tokens": rate_limit.requests_per_minute,
                "last_refill": now.timestamp()
            }
        
        bucket = self.fallback_cache[bucket_key]
        
        # Calculate refill
        time_passed = now.timestamp() - bucket["last_refill"]
        refill_rate = rate_limit.requests_per_minute / 60.0
        tokens_to_add = time_passed * refill_rate
        
        bucket["tokens"] = min(
            rate_limit.requests_per_minute + rate_limit.burst_allowance,
            bucket["tokens"] + tokens_to_add
        )
        bucket["last_refill"] = now.timestamp()
        
        # Check if request allowed
        if bucket["tokens"] >= 1:
            bucket["tokens"] -= 1
            return RateLimitResult(
                allowed=True,
                remaining=int(bucket["tokens"]),
                reset_time=now + timedelta(seconds=60/refill_rate),
                metadata={"strategy": "token_bucket", "backend": "memory"}
            )
        else:
            retry_after = int((1 - bucket["tokens"]) / refill_rate)
            return RateLimitResult(
                allowed=False,
                remaining=0,
                reset_time=now + timedelta(seconds=retry_after),
                retry_after=retry_after,
                metadata={"strategy": "token_bucket", "backend": "memory"}
            )
    
    async def _check_sliding_window(
        self,
        key_base: str,
        rate_limit: RateLimit
    ) -> RateLimitResult:
        """Sliding window rate limiting"""
        
        now = datetime.now(timezone.utc)
        window_key = f"{key_base}:sliding"
        
        if self.redis_client:
            # Use Redis sorted sets for precise sliding window
            lua_script = """
            local key = KEYS[1]
            local window = tonumber(ARGV[1])
            local limit = tonumber(ARGV[2])
            local now = tonumber(ARGV[3])
            local uuid = ARGV[4]
            
            -- Remove expired entries
            redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
            
            -- Count current entries
            local current = redis.call('ZCARD', key)
            
            if current < limit then
                -- Add current request
                redis.call('ZADD', key, now, uuid)
                redis.call('EXPIRE', key, window + 1)
                return {1, limit - current - 1, now + window}
            else
                -- Find oldest entry to determine reset time
                local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
                local reset_time = now + window
                if oldest[2] then
                    reset_time = tonumber(oldest[2]) + window
                end
                return {0, 0, reset_time}
            end
            """
            
            try:
                import uuid
                request_id = str(uuid.uuid4())
                
                result = await self.redis_client.eval(
                    lua_script,
                    1,
                    window_key,
                    60,  # 60-second window
                    rate_limit.requests_per_minute,
                    now.timestamp(),
                    request_id
                )
                
                allowed = bool(result[0])
                remaining = int(result[1])
                reset_timestamp = result[2]
                
                return RateLimitResult(
                    allowed=allowed,
                    remaining=remaining,
                    reset_time=datetime.fromtimestamp(reset_timestamp, timezone.utc),
                    metadata={"strategy": "sliding_window"}
                )
                
            except Exception as e:
                logger.error(f"Redis sliding window failed: {e}")
                return await self._memory_sliding_window(window_key, rate_limit, now)
        else:
            return await self._memory_sliding_window(window_key, rate_limit, now)
    
    async def _memory_sliding_window(
        self,
        window_key: str,
        rate_limit: RateLimit,
        now: datetime
    ) -> RateLimitResult:
        """Memory-based sliding window fallback"""
        
        if window_key not in self.fallback_cache:
            self.fallback_cache[window_key] = []
        
        window = self.fallback_cache[window_key]
        window_size = 60  # 60 seconds
        
        # Remove expired entries
        cutoff = now.timestamp() - window_size
        window[:] = [ts for ts in window if ts > cutoff]
        
        if len(window) < rate_limit.requests_per_minute:
            window.append(now.timestamp())
            return RateLimitResult(
                allowed=True,
                remaining=rate_limit.requests_per_minute - len(window),
                reset_time=datetime.fromtimestamp(min(window) + window_size, timezone.utc),
                metadata={"strategy": "sliding_window", "backend": "memory"}
            )
        else:
            oldest_request = min(window)
            reset_time = datetime.fromtimestamp(oldest_request + window_size, timezone.utc)
            
            return RateLimitResult(
                allowed=False,
                remaining=0,
                reset_time=reset_time,
                retry_after=int((reset_time - now).total_seconds()),
                metadata={"strategy": "sliding_window", "backend": "memory"}
            )
    
    async def _check_fixed_window(
        self,
        key_base: str,
        rate_limit: RateLimit
    ) -> RateLimitResult:
        """Fixed window rate limiting"""
        
        now = datetime.now(timezone.utc)
        window_start = now.replace(second=0, microsecond=0)
        window_key = f"{key_base}:fixed:{window_start.timestamp()}"
        
        if self.redis_client:
            try:
                # Atomic increment with expiration
                pipe = self.redis_client.pipeline()
                pipe.incr(window_key)
                pipe.expire(window_key, 120)  # Keep for 2 minutes
                results = await pipe.execute()
                
                current_count = results[0]
                
                if current_count <= rate_limit.requests_per_minute:
                    return RateLimitResult(
                        allowed=True,
                        remaining=rate_limit.requests_per_minute - current_count,
                        reset_time=window_start + timedelta(minutes=1),
                        metadata={"strategy": "fixed_window"}
                    )
                else:
                    return RateLimitResult(
                        allowed=False,
                        remaining=0,
                        reset_time=window_start + timedelta(minutes=1),
                        retry_after=int((window_start + timedelta(minutes=1) - now).total_seconds()),
                        metadata={"strategy": "fixed_window"}
                    )
                    
            except Exception as e:
                logger.error(f"Redis fixed window failed: {e}")
                return await self._memory_fixed_window(window_key, rate_limit, now, window_start)
        else:
            return await self._memory_fixed_window(window_key, rate_limit, now, window_start)
    
    async def _memory_fixed_window(
        self,
        window_key: str,
        rate_limit: RateLimit,
        now: datetime,
        window_start: datetime
    ) -> RateLimitResult:
        """Memory-based fixed window fallback"""
        
        if window_key not in self.fallback_cache:
            self.fallback_cache[window_key] = 0
        
        self.fallback_cache[window_key] += 1
        current_count = self.fallback_cache[window_key]
        
        # Clean up old windows
        current_window = window_start.timestamp()
        keys_to_remove = [
            key for key in self.fallback_cache.keys()
            if key.startswith(window_key.split(':fixed:')[0]) and
            float(key.split(':')[-1]) < current_window - 120
        ]
        for key in keys_to_remove:
            del self.fallback_cache[key]
        
        if current_count <= rate_limit.requests_per_minute:
            return RateLimitResult(
                allowed=True,
                remaining=rate_limit.requests_per_minute - current_count,
                reset_time=window_start + timedelta(minutes=1),
                metadata={"strategy": "fixed_window", "backend": "memory"}
            )
        else:
            return RateLimitResult(
                allowed=False,
                remaining=0,
                reset_time=window_start + timedelta(minutes=1),
                retry_after=int((window_start + timedelta(minutes=1) - now).total_seconds()),
                metadata={"strategy": "fixed_window", "backend": "memory"}
            )
    
    async def reset_rate_limit(
        self,
        identifier: str,
        endpoint: str = "default"
    ) -> bool:
        """Reset rate limit for identifier"""
        
        try:
            key_pattern = f"rate_limit:{identifier}:{endpoint}*"
            
            if self.redis_client:
                keys = await self.redis_client.keys(key_pattern)
                if keys:
                    await self.redis_client.delete(*keys)
                return True
            else:
                # Remove from memory cache
                keys_to_remove = [
                    key for key in self.fallback_cache.keys()
                    if key.startswith(f"rate_limit:{identifier}:{endpoint}")
                ]
                for key in keys_to_remove:
                    del self.fallback_cache[key]
                return True
                
        except Exception as e:
            logger.error(f"Failed to reset rate limit: {e}")
            return False
    
    async def get_rate_limit_info(
        self,
        identifier: str,
        endpoint: str = "default"
    ) -> Dict[str, Any]:
        """Get current rate limit information"""
        
        try:
            key_pattern = f"rate_limit:{identifier}:{endpoint}*"
            info = {"identifier": identifier, "endpoint": endpoint}
            
            if self.redis_client:
                keys = await self.redis_client.keys(key_pattern)
                info["active_windows"] = len(keys)
                
                # Get details for each key
                for key in keys[:5]:  # Limit to first 5 keys
                    key_info = await self.redis_client.hgetall(key)
                    if key_info:
                        info[key] = key_info
            else:
                matching_keys = [
                    key for key in self.fallback_cache.keys()
                    if key.startswith(f"rate_limit:{identifier}:{endpoint}")
                ]
                info["active_windows"] = len(matching_keys)
                info["memory_cache"] = {
                    key: self.fallback_cache[key] for key in matching_keys[:5]
                }
            
            return info
            
        except Exception as e:
            logger.error(f"Failed to get rate limit info: {e}")
            return {"error": str(e)}
    
    async def cleanup(self):
        """Cleanup resources"""
        try:
            if self.redis_client:
                await self.redis_client.close()
                logger.info("Rate limiter Redis connection closed")
        except Exception as e:
            logger.error(f"Error closing Redis connection: {e}")


# Global rate limiter instance
rate_limiter = RateLimiter()