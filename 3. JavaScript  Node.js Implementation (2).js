class CircuitOpenError extends Error {
  constructor(message = "Circuit breaker is OPEN") {
    super(message);
    this.name = "CircuitOpenError";
  }
}

class CachedCircuitFallback {
  constructor(
    breaker,
    { freshTtlMs = 30_000, staleTtlMs = 300_000, defaultValue = null } = {}
  ) {
    this.breaker = breaker;
    this.freshTtlMs = freshTtlMs;
    this.staleTtlMs = staleTtlMs;
    this.defaultValue = defaultValue;
    this.entry = null; // { value, fetchedAt }
  }

  fallbackResponse(now = Date.now()) {
    if (this.entry) {
      const ageMs = now - this.entry.fetchedAt;
      if (ageMs <= this.staleTtlMs) {
        return {
          value: this.entry.value,
          source: "stale_cache",
          ageMs,
        };
      }
    }

    if (this.defaultValue !== null && this.defaultValue !== undefined) {
      return {
        value: this.defaultValue,
        source: "default",
        ageMs: null,
      };
    }

    throw new CircuitOpenError(
      "Circuit is OPEN and no valid stale cache or default fallback is available"
    );
  }

  async call(fetchFn) {
    const now = Date.now();

    if (this.entry && now - this.entry.fetchedAt <= this.freshTtlMs) {
      return {
        value: this.entry.value,
        source: "fresh_cache",
        ageMs: now - this.entry.fetchedAt,
      };
    }

    try {
      this.breaker.beforeCall();
    } catch (err) {
      if (err instanceof CircuitOpenError) {
        return this.fallbackResponse(now);
      }
      throw err;
    }

    try {
      const value = await fetchFn();
      this.breaker.recordSuccess();
      this.entry = { value, fetchedAt: Date.now() };
      return { value, source: "live", ageMs: 0 };
    } catch (err) {
      this.breaker.recordFailure();
      return this.fallbackResponse(Date.now());
    }
  }
}