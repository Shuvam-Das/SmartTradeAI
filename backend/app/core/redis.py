try:
    import redis.asyncio as redis
except ImportError:
    redis = None  # type: ignore
from backend.app.core.config import settings
from backend.app.core.logger import get_logger

logger = get_logger("redis")


class RedisManager:
    """Institutional Redis Connection Manager (gracefully disabled in local mode)."""

    _client = None

    @classmethod
    async def get_client(cls):
        """Get or initialize the asynchronous Redis client."""
        if redis is None:
            return None
        if cls._client is None:
            try:
                cls._client = await redis.from_url(
                    settings.REDIS_URL,
                    decode_responses=True,
                    socket_timeout=5,
                    retry_on_timeout=True,
                )
                await cls._client.ping()
                logger.info("⚡ Connected to Redis at %s", settings.REDIS_URL)
            except Exception as e:
                logger.error("❌ Redis connection failed: %s", e)
                cls._client = None
        return cls._client

    @classmethod
    async def close(cls):
        """Gracefully close the Redis connection."""
        if cls._client:
            await cls._client.close()
            cls._client = None
            logger.info("💤 Redis connection closed.")


# Singleton
cache = RedisManager()
