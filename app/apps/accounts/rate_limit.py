from django.core.cache import cache


def _cache_key(scope, identifier):
    return f"accounts:rl:{scope}:{identifier}"


def is_rate_limited(scope, identifier, limit=10, window_seconds=300):
    """Return True if the caller has reached or exceeded the rate limit for (scope, identifier)."""
    key = _cache_key(scope, identifier)
    count = cache.get(key, 0)
    return isinstance(count, int) and count >= limit


def record_rate_limit_hit(scope, identifier, window_seconds=300):
    """Increment the rate-limit counter for (scope, identifier) within the rolling window."""
    key = _cache_key(scope, identifier)
    if cache.add(key, 1, timeout=window_seconds):
        return 1
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window_seconds)
        return 1


def reset_rate_limit(scope, identifier):
    """Clear rate-limit counter on successful authentication/action."""
    cache.delete(_cache_key(scope, identifier))
