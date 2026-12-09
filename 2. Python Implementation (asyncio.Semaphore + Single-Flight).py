import asyncio
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional


@dataclass
class _CacheEntry:
    value: Any
    fetched_at: float


class BoundedSingleFlightCache:
    """Deduplicates per-key misses while bounding total concurrent upstream fetches."""

    def __init__(
        self,
        *,
        max_concurrent_fetches: int = 8,
        fresh_ttl: float = 15.0,
        stale_ttl: float = 120.0,
    ) -> None:
        if max_concurrent_fetches < 1:
            raise ValueError("max_concurrent_fetches must be at least 1")
        self._semaphore = asyncio.Semaphore(max_concurrent_fetches)
        self.fresh_ttl = fresh_ttl
        self.stale_ttl = stale_ttl
        self._cache: dict[str, _CacheEntry] = {}
        self._inflight: dict[str, asyncio.Task[dict[str, Any]]] = {}

    def _stale_fallback(self, key: str, now: float, default: Any = None) -> Optional[dict[str, Any]]:
        entry = self._cache.get(key)
        if entry is not None:
            age = now - entry.fetched_at
            if age <= self.stale_ttl:
                return {"data": entry.value, "source": "stale_cache", "age_seconds": age}
        if default is not None:
            return {"data": default, "source": "default", "age_seconds": None}
        return None

    async def get_or_fetch(
        self,
        key: str,
        fetch_fn: Callable[[], Awaitable[Any]],
        *,
        default: Any = None,
    ) -> dict[str, Any]:
        now = time.monotonic()
        cached = self._cache.get(key)
        if cached is not None and (now - cached.fetched_at) <= self.fresh_ttl:
            return {"data": cached.value, "source": "fresh_cache", "age_seconds": now - cached.fetched_at}

        task = self._inflight.get(key)
        is_leader = False

        if task is None:
            is_leader = True

            async def _run_leader() -> dict[str, Any]:
                try:
                    # Only unique uncached keys acquire a concurrency permit
                    async with self._semaphore:
                        value = await fetch_fn()
                    self._cache[key] = _CacheEntry(value=value, fetched_at=time.monotonic())
                    return {"data": value, "source": "live", "age_seconds": 0.0}
                except Exception:
                    fallback = self._stale_fallback(key, time.monotonic(), default=default)
                    if fallback is not None:
                        return fallback
                    raise
                finally:
                    if self._inflight.get(key) is asyncio.current_task():
                        self._inflight.pop(key, None)

            task = asyncio.create_task(_run_leader())
            self._inflight[key] = task

        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if is_leader and not task.done():
                task.cancel()
            raise