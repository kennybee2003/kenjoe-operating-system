import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional, Protocol

logger = logging.getLogger("concurrency_metrics")


class ConcurrencyMetrics(Protocol):
    def inc_counter(self, name: str, labels: dict[str, str], value: int = 1) -> None: ...
    def set_gauge(self, name: str, value: float, labels: dict[str, str]) -> None: ...
    def observe_histogram(self, name: str, value: float, labels: dict[str, str]) -> None: ...


class InMemoryConcurrencyMetrics:
    """Drop-in collector for local inspection, tests, or custom exporters."""

    def __init__(self) -> None:
        self.counters: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        self.gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self.observations: dict[tuple[str, tuple[tuple[str, str], ...]], list[float]] = {}

    def _k(self, name: str, labels: dict[str, str]) -> tuple[str, tuple[tuple[str, str], ...]]:
        return (name, tuple(sorted(labels.items())))

    def inc_counter(self, name: str, labels: dict[str, str], value: int = 1) -> None:
        key = self._k(name, labels)
        self.counters[key] = self.counters.get(key, 0) + value

    def set_gauge(self, name: str, value: float, labels: dict[str, str]) -> None:
        self.gauges[self._k(name, labels)] = value

    def observe_histogram(self, name: str, value: float, labels: dict[str, str]) -> None:
        key = self._k(name, labels)
        self.observations.setdefault(key, []).append(value)


@dataclass
class _CacheEntry:
    value: Any
    fetched_at: float


class InstrumentedBoundedSingleFlightCache:
    def __init__(
        self,
        pool_name: str,
        metrics: ConcurrencyMetrics,
        *,
        max_concurrent_fetches: int = 8,
        fresh_ttl: float = 15.0,
        stale_ttl: float = 120.0,
        slow_wait_threshold: float = 0.25,
    ) -> None:
        if max_concurrent_fetches < 1:
            raise ValueError("max_concurrent_fetches must be at least 1")
        self.pool_name = pool_name
        self.metrics = metrics
        self._semaphore = asyncio.Semaphore(max_concurrent_fetches)
        self._active_permits = 0
        self.fresh_ttl = fresh_ttl
        self.stale_ttl = stale_ttl
        self.slow_wait_threshold = slow_wait_threshold
        self._cache: dict[str, _CacheEntry] = {}
        self._inflight: dict[str, asyncio.Task[dict[str, Any]]] = {}

    def _record_outcome(self, outcome: str) -> None:
        self.metrics.inc_counter(
            "singleflight_requests_total",
            {"pool": self.pool_name, "outcome": outcome},
        )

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
            self._record_outcome("fresh_cache")
            return {"data": cached.value, "source": "fresh_cache", "age_seconds": now - cached.fetched_at}

        task = self._inflight.get(key)
        is_leader = False

        if task is None:
            is_leader = True
            self._record_outcome("leader")

            async def _run_leader() -> dict[str, Any]:
                wait_start = time.monotonic()
                acquired = False
                try:
                    await self._semaphore.acquire()
                    acquired = True
                    wait_seconds = time.monotonic() - wait_start

                    self._active_permits += 1
                    self.metrics.set_gauge(
                        "semaphore_active_permits",
                        float(self._active_permits),
                        {"pool": self.pool_name},
                    )
                    self.metrics.observe_histogram(
                        "semaphore_wait_seconds",
                        wait_seconds,
                        {"pool": self.pool_name},
                    )
                    if wait_seconds >= self.slow_wait_threshold:
                        logger.warning(
                            json.dumps(
                                {
                                    "event": "semaphore_slow_acquire",
                                    "pool": self.pool_name,
                                    "key": key,
                                    "wait_seconds": round(wait_seconds, 4),
                                    "active_permits": self._active_permits,
                                }
                            )
                        )

                    value = await fetch_fn()
                    self._cache[key] = _CacheEntry(value=value, fetched_at=time.monotonic())
                    return {"data": value, "source": "live", "age_seconds": 0.0}
                except Exception:
                    fallback = self._stale_fallback(key, time.monotonic(), default=default)
                    if fallback is not None:
                        self._record_outcome("fallback")
                        return fallback
                    self._record_outcome("error")
                    raise
                finally:
                    if acquired:
                        self._active_permits -= 1
                        self.metrics.set_gauge(
                            "semaphore_active_permits",
                            float(self._active_permits),
                            {"pool": self.pool_name},
                        )
                        self._semaphore.release()
                    if self._inflight.get(key) is asyncio.current_task():
                        self._inflight.pop(key, None)

            task = asyncio.create_task(_run_leader())
            self._inflight[key] = task
        else:
            self._record_outcome("follower")

        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if is_leader and not task.done():
                task.cancel()
            raise