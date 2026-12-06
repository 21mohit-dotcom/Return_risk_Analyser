"""Redis cache for customer histories.

Reading a customer's orders and returns takes several queries (about 8 ms on a
laptop, more on a busy shared database). A returning customer is often scored
several times in a few minutes, so we keep their history in Redis, an in-memory
key-value store, for 10 minutes (FEATURE_CACHE_SECONDS).

Two rules keep the cache honest:
1. Every key has a time-to-live, so stale data disappears on its own.
2. When the API saves a new return for a customer, it deletes that customer's key
   at once ("invalidation"), so the next score sees the new return.

If Redis is down, scoring still works: we log a warning and read Postgres.
"""

from __future__ import annotations

import json
import logging

import redis

from app.ml.history import History

log = logging.getLogger(__name__)

KEY_PREFIX = "rg:history:v1:"  # bump v1 if the cached shape ever changes


def _key(customer_id: int) -> str:
    return f"{KEY_PREFIX}{customer_id}"


class HistoryCache:
    def __init__(self, client: redis.Redis | None, ttl_seconds: int) -> None:
        self.client = client
        self.ttl = ttl_seconds

    def get(self, customer_id: int) -> History | None:
        if self.client is None:
            return None
        try:
            raw = self.client.get(_key(customer_id))
        except redis.RedisError:
            log.warning("redis unavailable, reading history from postgres")
            return None
        if raw is None:
            return None
        history: History = json.loads(raw)
        return history

    def set(self, customer_id: int, history: History) -> None:
        if self.client is None:
            return
        try:
            self.client.set(_key(customer_id), json.dumps(history), ex=self.ttl)
        except redis.RedisError:
            log.warning("redis unavailable, history not cached")

    def invalidate(self, customer_id: int) -> None:
        if self.client is None:
            return
        try:
            self.client.delete(_key(customer_id))
        except redis.RedisError:
            log.warning("redis unavailable, could not invalidate history")
