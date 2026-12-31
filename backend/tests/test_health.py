import redis

from app.core.config import settings


def test_readiness_checks_database(client):
    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_readiness_fails_when_redis_is_unavailable(client, monkeypatch):
    class BrokenRedis:
        def ping(self):
            raise redis.exceptions.ConnectionError("offline")

    monkeypatch.setattr(settings, "redis_url", "redis://redis.example.test:6379/0")
    monkeypatch.setattr(redis.Redis, "from_url", lambda *_args, **_kwargs: BrokenRedis())

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["detail"]["status"] == "not_ready"
    assert response.json()["detail"]["dependencies"]["redis"]["status"] == "not_ready"
