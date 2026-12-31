import json

import pytest
import redis

from app.core.config import settings
from app.core.errors import ServiceUnavailable
from app.services import queue
from app.workers import runner


def test_production_enqueue_fails_when_redis_is_unavailable(monkeypatch):
    class BrokenRedis:
        def rpush(self, *_args):
            raise redis.exceptions.ConnectionError("offline")

    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "redis_url", "redis://redis.example.test:6379/0")
    monkeypatch.setattr(redis.Redis, "from_url", lambda *_args, **_kwargs: BrokenRedis())

    with pytest.raises(ServiceUnavailable):
        queue.enqueue("deliver_notification", {"notification_id": "test"})


def test_worker_retries_failed_task_and_dead_letters_after_limit(monkeypatch):
    class RecordingRedis:
        def __init__(self):
            self.queued = []

        def rpush(self, key, value):
            self.queued.append((key, value))

    client = RecordingRedis()

    def fail_task(*_args):
        raise RuntimeError("failure")

    monkeypatch.setattr(runner, "_run_task", fail_task)

    runner._process_message(client, json.dumps({"task": "notify", "payload": {}, "attempts": 1}))
    assert client.queued[0][0] == "mw:tasks"
    assert json.loads(client.queued[0][1])["attempts"] == 2

    client.queued.clear()
    runner._process_message(client, json.dumps({"task": "notify", "payload": {}, "attempts": 4}))
    assert client.queued[0][0] == "mw:tasks:dead"
    assert json.loads(client.queued[0][1])["attempts"] == 5


def test_worker_sends_malformed_message_to_dead_letter_queue():
    class RecordingRedis:
        def __init__(self):
            self.queued = []

        def rpush(self, key, value):
            self.queued.append((key, value))

    client = RecordingRedis()

    runner._process_message(client, "{not-json")

    assert client.queued == [("mw:tasks:dead", "{not-json")]


def test_worker_dead_letters_unknown_task_without_retrying():
    class RecordingRedis:
        def __init__(self):
            self.queued = []

        def rpush(self, key, value):
            self.queued.append((key, value))

    client = RecordingRedis()
    raw = json.dumps({"task": "missing_task", "payload": {}})

    runner._process_message(client, raw)

    assert client.queued == [("mw:tasks:dead", raw)]


def test_worker_restart_recovers_unacknowledged_tasks():
    class RecordingRedis:
        def __init__(self):
            self.pending = []
            self.processing = [
                "first",
                "second",
            ]

        def rpoplpush(self, source, destination):
            assert source == "mw:tasks:processing"
            assert destination == "mw:tasks"
            if not self.processing:
                return None
            raw = self.processing.pop()
            self.pending.insert(0, raw)
            return raw

    client = RecordingRedis()

    assert runner.recover_processing(client) == 2
    assert client.processing == []
    assert client.pending == ["first", "second"]
