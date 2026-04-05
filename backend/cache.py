"""
Simple in-memory cache with TTL for search results.
Keys are normalized query strings. Default TTL: 1 hour.
Thread-safe for asyncio (single-threaded event loop).
"""

import time
from models import SearchResponse

_TTL_SECONDS = 3600  # 1 hour

_store: dict[str, tuple[SearchResponse, float]] = {}


def _normalize(query: str) -> str:
    return query.lower().strip()


def get(query: str) -> SearchResponse | None:
    key = _normalize(query)
    entry = _store.get(key)
    if entry is None:
        return None
    result, expires_at = entry
    if time.monotonic() > expires_at:
        del _store[key]
        return None
    return result


def set(query: str, result: SearchResponse) -> None:
    key = _normalize(query)
    _store[key] = (result, time.monotonic() + _TTL_SECONDS)


def stats() -> dict:
    now = time.monotonic()
    valid = sum(1 for _, (_, exp) in _store.items() if exp > now)
    return {"cached_queries": valid, "total_entries": len(_store)}
