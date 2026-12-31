"""Redis-backed background worker.

Run with: python -m app.workers.runner
"""
import json
import logging
import time

from app.core.config import settings
from app.core.logging import configure_logging
from app.services.queue import UnknownTaskError, _run_task

logger = logging.getLogger(__name__)
MAX_TASK_ATTEMPTS = max(1, settings.queue_max_attempts)


def _process_message(client, raw_message: str) -> None:
    try:
        message = json.loads(raw_message)
        if not isinstance(message, dict) or not isinstance(message.get("task"), str):
            raise ValueError("Invalid background task message")
        payload = message.get("payload", {})
        if not isinstance(payload, dict):
            raise ValueError("Invalid background task payload")
        attempts = message.get("attempts", 0)
        if type(attempts) is not int or attempts < 0:
            raise ValueError("Invalid background task attempt count")
    except (json.JSONDecodeError, TypeError, ValueError):
        logger.exception("Discarding invalid background task message")
        client.rpush("mw:tasks:dead", raw_message)
        return

    try:
        _run_task(message["task"], payload)
    except UnknownTaskError:
        logger.error(
            "Unknown background task; moving it to dead letter queue task=%s",
            message["task"],
        )
        client.rpush("mw:tasks:dead", raw_message)
    except Exception:
        attempts = message.get("attempts", 0) + 1
        message["attempts"] = attempts
        serialized = json.dumps(message)
        if attempts >= MAX_TASK_ATTEMPTS:
            logger.exception("Background task exhausted retries; moving it to dead letter queue")
            client.rpush("mw:tasks:dead", serialized)
        else:
            logger.exception("Background task failed; retrying attempt %s", attempts + 1)
            client.rpush("mw:tasks", serialized)


def recover_processing(client) -> int:
    recovered = 0
    while client.rpoplpush("mw:tasks:processing", "mw:tasks"):
        recovered += 1
    return recovered


def main() -> None:
    configure_logging()
    if not settings.redis_url:
        raise SystemExit("REDIS_URL is required to run the worker")
    import redis

    client = redis.Redis.from_url(settings.redis_url)
    recovered = recover_processing(client)
    if recovered:
        logger.warning("Requeued %s unacknowledged background tasks after worker restart", recovered)
    logger.info("MinuteWay worker listening on mw:tasks")
    while True:
        raw_message = client.brpoplpush("mw:tasks", "mw:tasks:processing", timeout=5)
        if not raw_message:
            time.sleep(0.2)
            continue
        _process_message(client, raw_message)
        client.lrem("mw:tasks:processing", 1, raw_message)


if __name__ == "__main__":
    main()
