import hashlib
import json
import os
from typing import Any

from redis.exceptions import RedisError

from redis_client import get_redis_client


CACHE_ENABLED = os.getenv("CACHE_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}


def normalize_key_part(value: str) -> str:
    normalized = value.strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def get_cache_json(key: str) -> Any | None:
    if not CACHE_ENABLED:
        return None

    redis_client = get_redis_client()
    if redis_client is None:
        return None

    try:
        cached_value = redis_client.get(key)
        if cached_value is None:
            return None
        return json.loads(cached_value)
    except (RedisError, json.JSONDecodeError):
        return None


def set_cache_json(key: str, value: Any, ttl_seconds: int) -> None:
    if not CACHE_ENABLED:
        return

    redis_client = get_redis_client()
    if redis_client is None:
        return

    try:
        redis_client.setex(
            key,
            ttl_seconds,
            json.dumps(value, ensure_ascii=False, default=str),
        )
    except RedisError:
        return


def delete_cache_key(key: str) -> None:
    if not CACHE_ENABLED:
        return

    redis_client = get_redis_client()
    if redis_client is None:
        return

    try:
        redis_client.delete(key)
    except RedisError:
        return


def delete_cache_pattern(pattern: str) -> None:
    if not CACHE_ENABLED:
        return

    redis_client = get_redis_client()
    if redis_client is None:
        return

    try:
        keys = list(redis_client.scan_iter(match=pattern, count=100))
        if keys:
            redis_client.delete(*keys)
    except RedisError:
        return
