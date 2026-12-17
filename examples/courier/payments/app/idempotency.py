"""Remembers each idempotency key's answer for a day, in Redis."""

import json
import os

import redis


class IdempotencyStore:
    def __init__(self, ttl_seconds: int = 86400):
        self.r = redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379"))
        self.ttl = ttl_seconds

    def get(self, key: str) -> dict | None:
        raw = self.r.get(f"idem:{key}")
        return json.loads(raw) if raw else None

    def put(self, key: str, answer: dict) -> None:
        self.r.set(f"idem:{key}", json.dumps(answer), ex=self.ttl)
