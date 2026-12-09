import time
from dataclasses import dataclass
from typing import Callable, Generic, Optional, TypeVar

T = TypeVar("T")


class CircuitOpenError(Exception):
    """Raised when calls are rejected because the circuit is open."""


@dataclass
class CacheEntry(Generic[T]):
    value: T
    fetched_at: float


@dataclass
class FallbackResult(Generic[T]):
    value: T
    source: str  # "live" | "fresh_cache" | "stale_cache" | "default"
    age_seconds: Optional[float] = None


class CachedCircuitFallback(Generic[T]):
    def __init__(
        self,
        breaker,
        *,
        fresh_ttl: float = 30.0,
        stale_ttl: float = 300.0,
        default_value: Optional[T] = None,
    ) -> None:
        self.breaker = breaker
        self.fresh_ttl = fresh_ttl
        self.stale_ttl = stale_ttl
        self.default_value = default_value
        self._entry: Optional[CacheEntry[T]] = None

    def _stale_fallback(self, now: float) -> FallbackResult[T]:
        if self._entry is not None:
            age = now - self._entry.fetched_at
            if age <= self.stale_ttl:
                return FallbackResult(
                    value=self._entry.value,
                    source="stale_cache",
                    age_seconds=age,
                )
        if self.default_value is not None:
            return FallbackResult(value=self.default_value, source="default", age_seconds=None)
        raise CircuitOpenError("Circuit is OPEN and no valid stale cache or default is available")

    def call(self, fetch_fn: Callable[[], T]) -> FallbackResult[T]:
        now = time.monotonic()

        # 1. Serve fresh cache if still within fresh_ttl
        if self._entry is not None and (now - self._entry.fetched_at) <= self.fresh_ttl:
            return FallbackResult(
                value=self._entry.value,
                source="fresh_cache",
                age_seconds=now - self._entry.fetched_at,
            )

        # 2. If circuit is OPEN, skip live call and fall back immediately
        try:
            self.breaker.before_call()
        except CircuitOpenError:
            return self._stale_fallback(now)

        # 3. Attempt live call; update cache on success or fall back on failure
        try:
            value = fetch_fn()
        except Exception:
            self.breaker.record_failure()
            return self._stale_fallback(time.monotonic())

        self.breaker.record_success()
        self._entry = CacheEntry(value=value, fetched_at=time.monotonic())
        return FallbackResult(value=value, source="live", age_seconds=0.0)