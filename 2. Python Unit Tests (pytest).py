import pytest


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# Minimal clock-injectable helpers for deterministic testing
class CircuitOpenError(Exception):
    pass


class ClockedCircuitBreaker:
    def __init__(self, clock, *, failure_threshold=2, recovery_timeout=10.0):
        self.clock = clock
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state = "CLOSED"
        self.failures = 0
        self.opened_at = 0.0

    def _refresh(self):
        if self.state == "OPEN" and (self.clock() - self.opened_at) >= self.recovery_timeout:
            self.state = "HALF_OPEN"

    def before_call(self):
        self._refresh()
        if self.state == "OPEN":
            raise CircuitOpenError()

    def record_success(self):
        self.state = "CLOSED"
        self.failures = 0

    def record_failure(self):
        self._refresh()
        if self.state == "HALF_OPEN":
            self.state = "OPEN"
            self.opened_at = self.clock()
            return
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.state = "OPEN"
            self.opened_at = self.clock()


class ClockedRegistry:
    def __init__(self, clock, factory, *, idle_ttl=60.0, sweep_interval=10.0):
        self.clock = clock
        self.factory = factory
        self.idle_ttl = idle_ttl
        self.sweep_interval = sweep_interval
        self.entries = {}
        self.last_sweep = clock()

    def _sweep(self, now):
        cutoff = now - self.idle_ttl
        for k in [k for k, (_, last_seen) in self.entries.items() if last_seen < cutoff]:
            del self.entries[k]
        self.last_sweep = now

    def get(self, key):
        now = self.clock()
        if now - self.last_sweep >= self.sweep_interval:
            self._sweep(now)
        if key in self.entries:
            breaker, _ = self.entries[key]
            self.entries[key] = (breaker, now)
            return breaker
        breaker = self.factory(key)
        self.entries[key] = (breaker, now)
        return breaker

    def cleanup_idle(self):
        self._sweep(self.clock())


class ClockedFallbackCache:
    def __init__(self, clock, breaker, *, fresh_ttl=10.0, stale_ttl=60.0, default=None):
        self.clock = clock
        self.breaker = breaker
        self.fresh_ttl = fresh_ttl
        self.stale_ttl = stale_ttl
        self.default = default
        self.entry = None  # (value, fetched_at)

    def _fallback(self, now):
        if self.entry is not None:
            val, fetched_at = self.entry
            if (now - fetched_at) <= self.stale_ttl:
                return val, "stale_cache"
        if self.default is not None:
            return self.default, "default"
        raise CircuitOpenError()

    def call(self, fn):
        now = self.clock()
        if self.entry is not None and (now - self.entry[1]) <= self.fresh_ttl:
            return self.entry[0], "fresh_cache"

        try:
            self.breaker.before_call()
        except CircuitOpenError:
            return self._fallback(now)

        try:
            val = fn()
        except Exception:
            self.breaker.record_failure()
            return self._fallback(self.clock())

        self.breaker.record_success()
        self.entry = (val, self.clock())
        return val, "live"


def test_per_key_isolation():
    clock = FakeClock()
    reg = ClockedRegistry(
        clock,
        lambda _k: ClockedCircuitBreaker(clock, failure_threshold=2, recovery_timeout=30.0),
    )

    bad = reg.get("tenant-bad")
    good = reg.get("tenant-good")

    for _ in range(2):
        bad.before_call()
        bad.record_failure()

    assert bad.state == "OPEN"
    with pytest.raises(CircuitOpenError):
        bad.before_call()

    # Sibling key remains unaffected
    good.before_call()
    good.record_success()
    assert good.state == "CLOSED"


def test_idle_eviction_keeps_active_keys():
    clock = FakeClock()
    created = []

    def make_breaker(key):
        created.append(key)
        return ClockedCircuitBreaker(clock)

    reg = ClockedRegistry(clock, make_breaker, idle_ttl=50.0, sweep_interval=10.0)
    reg.get("idle-key")

    clock.advance(30.0)
    reg.get("active-key")  # Refreshes active-key at t=1030

    clock.advance(25.0)  # t=1055: idle-key has been idle 55s (>50s), active-key idle 25s
    reg.cleanup_idle()

    assert "idle-key" not in reg.entries
    assert "active-key" in reg.entries

    reg.get("idle-key")
    assert created.count("idle-key") == 2


def test_fallback_fresh_stale_and_expired():
    clock = FakeClock()
    breaker = ClockedCircuitBreaker(clock, failure_threshold=1, recovery_timeout=100.0)
    cache = ClockedFallbackCache(clock, breaker, fresh_ttl=10.0, stale_ttl=40.0)

    # Live fetch populates cache at t=1000
    assert cache.call(lambda: {"v": 1}) == ({"v": 1}, "live")

    # Within fresh_ttl (t=1005)
    clock.advance(5.0)
    assert cache.call(lambda: pytest.fail("should not call upstream")) == ({"v": 1}, "fresh_cache")

    # Trip breaker at t=1015 (past fresh_ttl, within stale_ttl)
    clock.advance(10.0)
    breaker.before_call()
    breaker.record_failure()
    assert breaker.state == "OPEN"

    assert cache.call(lambda: pytest.fail("breaker open")) == ({"v": 1}, "stale_cache")

    # Past stale_ttl (t=1045 -> age 45s > 40s) with no default -> raises
    clock.advance(30.0)
    with pytest.raises(CircuitOpenError):
        cache.call(lambda: pytest.fail("breaker open"))