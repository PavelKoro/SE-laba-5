import hashlib
import os
import time

from fastapi import HTTPException, Request
from redis.exceptions import RedisError

from redis_client import get_redis_client


RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
LOGIN_RATE_LIMIT = int(os.getenv("LOGIN_RATE_LIMIT", "5"))
LOGIN_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60"))


def _normalize_login(login: str) -> str:
    normalized = login.strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _get_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    if request.client is None:
        return "unknown"
    return request.client.host


def check_login_rate_limit(request: Request, login: str) -> dict[str, str]:
    if not RATE_LIMIT_ENABLED:
        return {}

    redis_client = get_redis_client()
    if redis_client is None:
        return {}

    current_time = int(time.time())
    window_start = current_time // LOGIN_RATE_LIMIT_WINDOW_SECONDS
    reset_timestamp = (window_start + 1) * LOGIN_RATE_LIMIT_WINDOW_SECONDS
    retry_after = max(reset_timestamp - current_time, 0)

    client_ip = _get_client_ip(request)
    login_hash = _normalize_login(login)
    key = f"rate_limit:login:{client_ip}:{login_hash}:{window_start}"

    try:
        current_count = int(redis_client.incr(key))
        if current_count == 1:
            redis_client.expire(key, LOGIN_RATE_LIMIT_WINDOW_SECONDS + 5)
    except RedisError:
        return {}

    remaining = max(LOGIN_RATE_LIMIT - current_count, 0)
    headers = {
        "X-RateLimit-Limit": str(LOGIN_RATE_LIMIT),
        "X-RateLimit-Remaining": str(remaining),
        "X-RateLimit-Reset": str(reset_timestamp),
    }

    if current_count > LOGIN_RATE_LIMIT:
        headers["Retry-After"] = str(retry_after)
        raise HTTPException(
            status_code=429,
            detail="Слишком много попыток входа. Повторите запрос позже.",
            headers=headers,
        )

    return headers
