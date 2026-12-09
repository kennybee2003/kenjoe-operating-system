import asyncio
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional


@dataclass
class _CacheEntry:
    value: Any
    fetched_at: float


class SingleFlightCache:
    """Deduplicates concurrent cache-miss fetches per key in asyncio."""

    def __init__(
        self,
        *,
        fresh_ttl: float = 15.0,
        stale_ttl: float = 120.0,
    ) -> None:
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
            age = now - cached.fetched_at
            return {"data": cached.value, "source": "fresh_cache", "age_seconds": age}

        task = self._inflight.get(key)
        is_leader = False

        if task is None:
            is_leader = True

            async def _run_leader() -> dict[str, Any]:
                try:
                    value = await fetch_fn()
                    self._cache[key] = _CacheEntry(value=value, fetched_at=time.monotonic())
                    return {"data": value, "source": "live", "age_seconds": 0.0}
                except Exception:
                    fallback = self._stale_fallback(key, time.monotonic(), default=default)
                    if fallback is not None:
                        return fallback
                    raise
                finally:
                    # Remove only if this task is still the registered entry
                    if self._inflight.get(key) is asyncio.current_task():
                        self._inflight.pop(key, None)

            task = asyncio.create_task(_run_leader())
            self._inflight[key] = task

        try:
            # Shield prevents one waiter's cancellation from cancelling the shared leader task
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if is_leader and not task.done():
                task.cancel()
            raise