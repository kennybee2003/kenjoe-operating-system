import asyncio
import json
import logging
import random
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("resilient_http")


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitOpenError(Exception):
    pass


class TransientHTTPError(Exception):
    def __init__(self, status_code: int, message: str = "") -> None:
        super().__init__(message or f"Transient HTTP {status_code}")
        self.status_code = status_code


class PermanentHTTPError(Exception):
    def __init__(self, status_code: int, message: str = "") -> None:
        super().__init__(message or f"Permanent HTTP {status_code}")
        self.status_code = status_code


class MetricsSink:
    def __init__(self) -> None:
        self.counters: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        self.gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}

    def inc(self, name: str, labels: Optional[dict[str, str]] = None, value: int = 1) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        self.counters[key] = self.counters.get(key, 0) + value

    def set_gauge(self, name: str, value: float, labels: Optional[dict[str, str]] = None) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        self.gauges[key] = value


_STATE_CODE = {CircuitState.CLOSED: 0.0, CircuitState.HALF_OPEN: 1.0, CircuitState.OPEN: 2.0}


class KeyedCircuitBreaker:
    def __init__(
        self,
        key: str,
        metrics: MetricsSink,
        *,
        failure_threshold: int = 4,
        recovery_timeout: float = 15.0,
        half_open_successes: int = 2,
    ) -> None:
        self.key = key
        self.metrics = metrics
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_successes = half_open_successes
        self._lock = threading.Lock()
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._probe_successes = 0
        self._opened_at = 0.0

    def _transition_locked(self, next_state: CircuitState, now: float) -> None:
        prev = self._state
        if prev == next_state:
            return
        self._state = next_state
        if next_state == CircuitState.OPEN:
            self._opened_at = now
            self._probe_successes = 0
        elif next_state == CircuitState.HALF_OPEN:
            self._probe_successes = 0
        elif next_state == CircuitState.CLOSED:
            self._failures = 0
            self._probe_successes = 0

        self.metrics.inc("http_breaker_transitions_total", {"key": self.key, "from": prev.value, "to": next_state.value})
        self.metrics.set_gauge("http_breaker_state", _STATE_CODE[next_state], {"key": self.key})
        logger.warning(
            json.dumps(
                {
                    "event": "breaker_transition",
                    "key": self.key,
                    "from": prev.value,
                    "to": next_state.value,
                    "failures": self._failures,
                }
            )
        )

    def _refresh_locked(self, now: float) -> None:
        if self._state == CircuitState.OPEN and (now - self._opened_at) >= self.recovery_timeout:
            self._transition_locked(CircuitState.HALF_OPEN, now)

    def before_call(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._refresh_locked(now)
            if self._state == CircuitState.OPEN:
                raise CircuitOpenError(f"Breaker OPEN for {self.key}")

    def record_success(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._refresh_locked(now)
            if self._state == CircuitState.HALF_OPEN:
                self._probe_successes += 1
                if self._probe_successes >= self.half_open_successes:
                    self._transition_locked(CircuitState.CLOSED, now)
            else:
                self._failures = 0

    def record_failure(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._refresh_locked(now)
            if self._state == CircuitState.HALF_OPEN:
                self._transition_locked(CircuitState.OPEN, now)
                return
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._transition_locked(CircuitState.OPEN, now)

    @property
    def state(self) -> CircuitState:
        now = time.monotonic()
        with self._lock:
            self._refresh_locked(now)
            return self._state


@dataclass
class _Entry:
    breaker: KeyedCircuitBreaker
    last_seen: float = field(default_factory=time.monotonic)


class BreakerRegistry:
    def __init__(
        self,
        metrics: MetricsSink,
        *,
        idle_ttl: float = 300.0,
        max_keys: int = 5_000,
        sweep_interval: float = 30.0,
        breaker_kwargs: Optional[dict[str, Any]] = None,
    ) -> None:
        self.metrics = metrics
        self.idle_ttl = idle_ttl
        self.max_keys = max_keys
        self.sweep_interval = sweep_interval
        self.breaker_kwargs = breaker_kwargs or {}
        self._lock = threading.Lock()
        self._entries: dict[str, _Entry] = {}
        self._last_sweep = time.monotonic()

    def _sweep_locked(self, now: float) -> None:
        cutoff = now - self.idle_ttl
        stale = [k for k, v in self._entries.items() if v.last_seen < cutoff]
        for k in stale:
            del self._entries[k]
        self._last_sweep = now

    def get(self, key: str) -> KeyedCircuitBreaker:
        now = time.monotonic()
        with self._lock:
            if (now - self._last_sweep) >= self.sweep_interval:
                self._sweep_locked(now)
            if key in self._entries:
                self._entries[key].last_seen = now
                return self._entries[key].breaker
            if len(self._entries) >= self.max_keys:
                oldest = min(self._entries.items(), key=lambda item: item[1].last_seen)[0]
                del self._entries[oldest]
            breaker = KeyedCircuitBreaker(key, self.metrics, **self.breaker_kwargs)
            self._entries[key] = _Entry(breaker=breaker, last_seen=now)
            return breaker


@dataclass
class _CachedValue:
    payload: Any
    fetched_at: float


class ResilientHttpClient:
    def __init__(
        self,
        client: httpx.AsyncClient,
        registry: BreakerRegistry,
        *,
        max_attempts: int = 3,
        base_delay: float = 0.2,
        max_delay: float = 3.0,
        total_timeout: float = 8.0,
        fresh_ttl: float = 15.0,
        stale_ttl: float = 120.0,
        key_fn: Optional[Callable[[str, str], str]] = None,
    ) -> None:
        self.client = client
        self.registry = registry
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.total_timeout = total_timeout
        self.fresh_ttl = fresh_ttl
        self.stale_ttl = stale_ttl
        self.key_fn = key_fn or (lambda method, url: f"{method}:{urlparse(url).netloc}")
        self._cache: dict[str, _CachedValue] = {}

    def _record_source(self, key: str, source: str, age: Optional[float] = None) -> None:
        self.registry.metrics.inc("http_responses_total", {"key": key, "source": source})
        if source in ("stale_cache", "default"):
            logger.info(json.dumps({"event": "http_fallback", "key": key, "source": source, "age_s": age}))

    def _fallback(self, cache_key: str, breaker_key: str, default: Any, now: float) -> dict[str, Any]:
        entry = self._cache.get(cache_key)
        if entry is not None:
            age = now - entry.fetched_at
            if age <= self.stale_ttl:
                self._record_source(breaker_key, "stale_cache", age)
                return {"data": entry.payload, "source": "stale_cache", "age_seconds": age}
        if default is not None:
            self._record_source(breaker_key, "default")
            return {"data": default, "source": "default", "age_seconds": None}
        self._record_source(breaker_key, "error")
        raise CircuitOpenError(f"No fallback available for {breaker_key}")

    async def request_json(
        self,
        method: str,
        url: str,
        *,
        cache_key: Optional[str] = None,
        default: Any = None,
        parse_fn: Callable[[httpx.Response], Any] = lambda r: r.json(),
    ) -> dict[str, Any]:
        upper_method = method.upper()
        breaker_key = self.key_fn(upper_method, url)
        ckey = cache_key or f"{upper_method}:{url}"
        breaker = self.registry.get(breaker_key)
        now = time.monotonic()

        cached = self._cache.get(ckey)
        if cached is not None and (now - cached.fetched_at) <= self.fresh_ttl:
            age = now - cached.fetched_at
            self._record_source(breaker_key, "fresh_cache", age)
            return {"data": cached.payload, "source": "fresh_cache", "age_seconds": age}

        try:
            breaker.before_call()
        except CircuitOpenError:
            return self._fallback(ckey, breaker_key, default, now)

        retryable_method = upper_method in {"GET", "HEAD", "OPTIONS"}
        attempts_allowed = self.max_attempts if retryable_method else 1
        deadline = time.monotonic() + self.total_timeout

        for attempt in range(attempts_allowed):
            try:
                resp = await self.client.request(upper_method, url)
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise TransientHTTPError(resp.status_code)
                if resp.status_code >= 400:
                    raise PermanentHTTPError(resp.status_code)

                payload = parse_fn(resp)
                breaker.record_success()
                self._cache[ckey] = _CachedValue(payload=payload, fetched_at=time.monotonic())
                self._record_source(breaker_key, "live", 0.0)
                return {"data": payload, "source": "live", "age_seconds": 0.0}

            except PermanentHTTPError:
                self._record_source(breaker_key, "error")
                raise

            except (httpx.TimeoutException, httpx.TransportError, TransientHTTPError):
                breaker.record_failure()
                if breaker.state == CircuitState.OPEN or attempt == attempts_allowed - 1:
                    return self._fallback(ckey, breaker_key, default, time.monotonic())

                cap = min(self.max_delay, self.base_delay * (2 ** attempt))
                delay = random.uniform(0.0, cap)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return self._fallback(ckey, breaker_key, default, time.monotonic())
                await asyncio.sleep(min(delay, remaining))

        return self._fallback(ckey, breaker_key, default, time.monotonic())