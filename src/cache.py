"""
cache.py — Voice script caching layer for RapidSales.ai

Cache key strategy:
  voice:{industry}:{product_category}
  e.g.  voice:real_estate:crm_software

TTL: 7 days — industry + product combos don't change week-to-week.
     If a client updates their product description, call invalidate().

Cache miss: fall through to LLM, store result, return to caller.
Cache hit:  return immediately, log cache_hit=True, cost saved.

Uses Redis. Falls back to a local in-memory dict if Redis is unavailable
so the pipeline never stops working.
"""

import hashlib
import json
import time
import logging
import os
from typing import Optional

log = logging.getLogger("rapidsales.cache")

# Read REDIS_URL from env (same as config.py) to avoid circular import
_REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

# ─── Try to import Redis; gracefully degrade if not installed ─────────────────
try:
    import redis as redis_lib
    _REDIS_AVAILABLE = True
except ImportError:
    _REDIS_AVAILABLE = False
    log.warning("redis package not installed — using in-memory fallback cache")


class ScriptCache:

    def __init__(self, redis_url: str = "redis://localhost:6379", default_ttl: int = 604800):
        self.default_ttl = default_ttl   # 7 days in seconds
        self._mem: dict = {}             # in-memory fallback
        self._redis = None

        if _REDIS_AVAILABLE:
            try:
                self._redis = redis_lib.from_url(redis_url, decode_responses=True)
                self._redis.ping()
                log.info("Cache: connected to Redis at %s", redis_url)
            except Exception as e:
                log.warning("Cache: Redis unavailable (%s) — using in-memory fallback", e)
                self._redis = None

    # ─── Key generation ───────────────────────────────────────────────────────

    def make_key(self, industry: str, product_category: str) -> str:
        """
        Normalize inputs and build a stable cache key.
        Lowercase + strip so "Real Estate" == "real estate".
        """
        normalized = f"{industry.strip().lower()}:{product_category.strip().lower()}"
        # Short hash suffix prevents key collision on similar strings
        suffix = hashlib.md5(normalized.encode()).hexdigest()[:8]
        return f"voice:{normalized}:{suffix}"

    # ─── Get / Set / Delete ───────────────────────────────────────────────────

    def get(self, industry: str, product_category: str) -> Optional[str]:
        """Return cached script or None on miss."""
        key = self.make_key(industry, product_category)

        if self._redis:
            value = self._redis.get(key)
            if value:
                log.debug("Cache HIT — key=%s", key)
                return value
            log.debug("Cache MISS — key=%s", key)
            return None

        # In-memory fallback
        entry = self._mem.get(key)
        if entry and entry["expires_at"] > time.time():
            return entry["value"]
        if entry:
            del self._mem[key]          # expired
        return None

    def set(self, industry: str, product_category: str, script: str, ttl: Optional[int] = None):
        """Store a script. TTL defaults to 7 days."""
        key = self.make_key(industry, product_category)
        ttl = ttl or self.default_ttl

        if self._redis:
            self._redis.setex(key, ttl, script)
            log.debug("Cache SET — key=%s ttl=%ds", key, ttl)
            return

        # In-memory fallback
        self._mem[key] = {
            "value":      script,
            "expires_at": time.time() + ttl,
        }

    def invalidate(self, industry: str, product_category: str):
        """
        Call this when a client updates their product description.
        Removes the cached script so the next request regenerates it.
        """
        key = self.make_key(industry, product_category)
        if self._redis:
            self._redis.delete(key)
            log.info("Cache INVALIDATED — key=%s", key)
        else:
            self._mem.pop(key, None)

    def invalidate_all_for_product(self, product_category: str):
        """
        Remove all cached scripts for a product across all industries.
        Useful when a client changes their product entirely.
        """
        pattern = f"voice:*:{product_category.strip().lower()}:*"
        if self._redis:
            keys = self._redis.keys(pattern)
            if keys:
                self._redis.delete(*keys)
                log.info("Cache INVALIDATED %d keys matching %s", len(keys), pattern)
        else:
            to_delete = [k for k in self._mem if product_category.lower() in k]
            for k in to_delete:
                del self._mem[k]


# Module-level singleton — import this everywhere
script_cache = ScriptCache(redis_url=_REDIS_URL)
