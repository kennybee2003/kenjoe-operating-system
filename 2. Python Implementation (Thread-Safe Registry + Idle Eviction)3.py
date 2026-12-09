import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Generic, Optional, TypeVar

B = TypeVar("B")


@dataclass
class _RegistryEntry(Generic[B]):
    breaker: B
    last_seen: float = field(default_factory=time.monotonic)


class CircuitBreakerRegistry(Generic[B]):
    """Thread-safe registry of per-key breakers with idle TTL eviction."""

    def __init__(
        self,
        factory: Callable[[str], B],
        *,
        idle_ttl_seconds: float = 300.0,
        max_keys: Optional[int] = 10_000,
        sweep_interval_seconds: float = 30.0,
    ) -> None:
        if idle_ttl_seconds <= 0:
            raise ValueError("idle_ttl_seconds must be positive")
        if max_keys is not None and max_keys < 1:
            raise ValueError("max_keys must be at least 1")

        self._factory = factory
        self._idle_ttl = idle_ttl_seconds
        self._max_keys = max_keys
        self._sweep_interval = sweep_interval_seconds
        self._lock = threading.Lock()
        self._entries: dict[str, _RegistryEntry[B]] = {}
        self._last_sweep = time.monotonic()

    def _evict_expired_locked(self, now: float) -> int:
        cutoff = now - self._idle_ttl
        expired_keys = [k for k, entry in self._entries.items() if entry.last_seen < cutoff]
        for key in expired_keys:
            del self._entries[key]
        self._last_sweep = now
        return len(expired_keys)

    def _evict_oldest_if_full_locked(self) -> None:
        if self._max_keys is None or len(self._entries) < self._max_keys:
            return
        # Evict the least-recently-seen key to stay within max_keys
        oldest_key = min(self._entries.items(), key=lambda item: item[1].last_seen)[0]
        del self._entries[oldest_key]

    def get(self, key: str) -> B:
        now = time.monotonic()
        with self._lock:
            if (now - self._last_sweep) >= self._sweep_interval:
                self._evict_expired_locked(now)

            entry = self._entries.get(key)
            if entry is not None:
                entry.last_seen = now
                return entry.breaker

            self._evict_oldest_if_full_locked()
            breaker = self._factory(key)
            self._entries[key] = _RegistryEntry(breaker=breaker, last_seen=now)
            return breaker

    def cleanup_idle(self) -> int:
        """Manually evict all breakers idle longer than idle_ttl_seconds."""
        now = time.monotonic()
        with self._lock:
            return self._evict_expired_locked(now)

    def size(self) -> int:
        with self._lock:
            return len(self._entries)