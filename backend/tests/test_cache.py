import fakeredis
import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.ml.cache import HistoryCache

HISTORY = {"customers": [{"customer_id": 1, "signup_date": "2017-01-01"}]}


def test_set_get_invalidate() -> None:
    client = fakeredis.FakeRedis()
    cache = HistoryCache(client, ttl_seconds=600)
    assert cache.get(1) is None
    cache.set(1, HISTORY)
    assert cache.get(1) == HISTORY
    assert 0 < client.ttl("rg:history:v1:1") <= 600  # expires on its own
    cache.invalidate(1)
    assert cache.get(1) is None


def test_redis_down_means_cache_miss_not_error() -> None:
    down = redis.Redis(
        host="127.0.0.1", port=1, socket_connect_timeout=0.05, retry=Retry(NoBackoff(), 0)
    )
    cache = HistoryCache(down, ttl_seconds=600)
    assert cache.get(1) is None
    cache.set(1, HISTORY)
    cache.invalidate(1)


def test_no_client_is_allowed() -> None:
    cache = HistoryCache(None, ttl_seconds=600)
    cache.set(1, HISTORY)
    assert cache.get(1) is None
    cache.invalidate(1)
