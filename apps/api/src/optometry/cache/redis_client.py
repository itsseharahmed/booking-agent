from functools import lru_cache

from redis import Redis
from redis.exceptions import RedisError

from optometry.core.config import get_redis_url


# creates a redis client with short connection timeouts
def create_redis_client() -> Redis:
    return Redis.from_url(
        get_redis_url(),
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
    )


# provides one shared client per process.
# Each Redis instance owns a connection pool, and a request-scoped
# dependency that builds its own leaks that pool and pays for a fresh
# connection health check every request. The pool is thread-safe and
# meant to be reused. Callers that close the client with a context
# manager must keep using create_redis_client instead.
@lru_cache(maxsize=1)
def get_shared_redis_client() -> Redis:
    return create_redis_client()


# checks whether redis is reachable
def redis_is_available(client: Redis) -> bool:
    try:
        return bool(client.ping())
    except RedisError:
        return False
