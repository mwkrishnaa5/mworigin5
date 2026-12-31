from sqlalchemy import text

from app.core.config import settings
from app.core.db import engine


def database_ready() -> tuple[bool, str]:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:
        return False, type(exc).__name__


def redis_ready() -> tuple[bool, str]:
    if not settings.redis_url:
        if settings.environment.strip().lower() in {"prod", "production"}:
            return False, "not_configured"
        return True, "not_required"
    try:
        import redis

        client = redis.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        if client.ping():
            return True, "ok"
        return False, "ping_failed"
    except Exception as exc:
        return False, type(exc).__name__


def readiness_payload() -> dict:
    database_ok, database_detail = database_ready()
    redis_ok, redis_detail = redis_ready()
    ready = database_ok and redis_ok
    return {
        "status": "ready" if ready else "not_ready",
        "service": "minuteway-api",
        "environment": settings.environment,
        "dependencies": {
            "database": {
                "status": "ready" if database_ok else "not_ready",
                "detail": database_detail,
            },
            "redis": {
                "status": "ready" if redis_ok else "not_ready",
                "detail": redis_detail,
            },
        },
    }
