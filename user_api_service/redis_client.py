import os
from functools import lru_cache

import redis


def _env_bool(name: str, default: str = "true") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
CACHE_ENABLED = _env_bool("CACHE_ENABLED", "true")
RATE_LIMIT_ENABLED = _env_bool("RATE_LIMIT_ENABLED", "true")


@lru_cache(maxsize=1)
def get_redis_client() -> redis.Redis | None:
    if not CACHE_ENABLED and not RATE_LIMIT_ENABLED:
        return None

    return redis.Redis(
        host=REDIS_HOST,
        port=REDIS_PORT,
        db=REDIS_DB,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
