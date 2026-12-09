const STATE_CODE = { CLOSED: 0, HALF_OPEN: 1, OPEN: 2 };

class CircuitOpenError extends Error {
  constructor(message = "Circuit breaker is OPEN") {
    super(message);
    this.name = "CircuitOpenError";
  }
}

class TransientHTTPError extends Error {
  constructor(status) {
    super(`Transient HTTP ${status}`);
    this.name = "TransientHTTPError";
    this.status = status;
  }
}

class PermanentHTTPError extends Error {
  constructor(status) {
    super(`Permanent HTTP ${status}`);
    this.name = "PermanentHTTPError";
    this.status = status;
  }
}

class MetricsSink {
  constructor() {
    this.counters = new Map();
    this.gauges = new Map();
  }

  #key(name, labels = {}) {
    const tagStr = Object.entries(labels)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, v]) => `${k}=${v}`)
      .join(",");
    return `${name}|${tagStr}`;
  }

  inc(name, labels = {}, value = 1) {
    const k = this.#key(name, labels);
    this.counters.set(k, (this.counters.get(k) ?? 0) + value);
  }

  setGauge(name, value, labels = {}) {
    const k = this.#key(name, labels);
    this.gauges.set(k, value);
  }
}

class KeyedCircuitBreaker {
  constructor(
    key,
    metrics,
    { failureThreshold = 4, recoveryTimeoutMs = 15_000, halfOpenSuccesses = 2 } = {}
  ) {
    this.key = key;
    this.metrics = metrics;
    this.failureThreshold = failureThreshold;
    this.recoveryTimeoutMs = recoveryTimeoutMs;
    this.halfOpenSuccesses = halfOpenSuccesses;
    this.state = "CLOSED";
    this.failures = 0;
    this.probeSuccesses = 0;
    this.openedAt = 0;
  }

  #transition(nextState, now) {
    const prev = this.state;
    if (prev === nextState) return;
    this.state = nextState;
    if (nextState === "OPEN") {
      this.openedAt = now;
      this.probeSuccesses = 0;
    } else if (nextState === "HALF_OPEN") {
      this.probeSuccesses = 0;
    } else if (nextState === "CLOSED") {
      this.failures = 0;
      this.probeSuccesses = 0;
    }

    this.metrics.inc("http_breaker_transitions_total", {
      key: this.key,
      from: prev,
      to: nextState,
    });
    this.metrics.setGauge("http_breaker_state", STATE_CODE[nextState], { key: this.key });
    console.warn(
      JSON.stringify({
        event: "breaker_transition",
        key: this.key,
        from: prev,
        to: nextState,
        failures: this.failures,
      })
    );
  }

  #refresh(now) {
    if (this.state === "OPEN" && now - this.openedAt >= this.recoveryTimeoutMs) {
      this.#transition("HALF_OPEN", now);
    }
  }

  beforeCall() {
    const now = Date.now();
    this.#refresh(now);
    if (this.state === "OPEN") {
      throw new CircuitOpenError(`Breaker OPEN for ${this.key}`);
    }
  }

  recordSuccess() {
    const now = Date.now();
    this.#refresh(now);
    if (this.state === "HALF_OPEN") {
      this.probeSuccesses += 1;
      if (this.probeSuccesses >= this.halfOpenSuccesses) {
        this.#transition("CLOSED", now);
      }
    } else {
      this.failures = 0;
    }
  }

  recordFailure() {
    const now = Date.now();
    this.#refresh(now);
    if (this.state === "HALF_OPEN") {
      this.#transition("OPEN", now);
      return;
    }
    this.failures += 1;
    if (this.failures >= this.failureThreshold) {
      this.#transition("OPEN", now);
    }
  }
}

class BreakerRegistry {
  constructor(
    metrics,
    {
      idleTtlMs = 300_000,
      maxKeys = 5_000,
      sweepIntervalMs = 30_000,
      breakerOptions = {},
    } = {}
  ) {
    this.metrics = metrics;
    this.idleTtlMs = idleTtlMs;
    this.maxKeys = maxKeys;
    this.sweepIntervalMs = sweepIntervalMs;
    this.breakerOptions = breakerOptions;
    this.entries = new Map();
    this.lastSweep = Date.now();
  }

  #sweep(now) {
    const cutoff = now - this.idleTtlMs;
    for (const [k, entry] of this.entries.entries()) {
      if (entry.lastSeen < cutoff) this.entries.delete(k);
    }
    this.lastSweep = now;
  }

  get(key) {
    const now = Date.now();
    if (now - this.lastSweep >= this.sweepIntervalMs) this.#sweep(now);

    const existing = this.entries.get(key);
    if (existing) {
      existing.lastSeen = now;
      return existing.breaker;
    }

    if (this.entries.size >= this.maxKeys) {
      let oldestKey = null;
      let oldestSeen = Infinity;
      for (const [k, entry] of this.entries.entries()) {
        if (entry.lastSeen < oldestSeen) {
          oldestSeen = entry.lastSeen;
          oldestKey = k;
        }
      }
      if (oldestKey !== null) this.entries.delete(oldestKey);
    }

    const breaker = new KeyedCircuitBreaker(key, this.metrics, this.breakerOptions);
    this.entries.set(key, { breaker, lastSeen: now });
    return breaker;
  }
}

function sleep(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason ?? new DOMException("Aborted", "AbortError"));
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    function onAbort() {
      clearTimeout(timer);
      reject(signal.reason ?? new DOMException("Aborted", "AbortError"));
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

class ResilientHttpClient {
  constructor(
    registry,
    {
      maxAttempts = 3,
      baseDelayMs = 200,
      maxDelayMs = 3_000,
      attemptTimeoutMs = 2_000,
      totalTimeoutMs = 8_000,
      freshTtlMs = 15_000,
      staleTtlMs = 120_000,
      keyFn = (method, url) => `${method}:${new URL(url).host}`,
    } = {}
  ) {
    this.registry = registry;
    this.maxAttempts = maxAttempts;
    this.baseDelayMs = baseDelayMs;
    this.maxDelayMs = maxDelayMs;
    this.attemptTimeoutMs = attemptTimeoutMs;
    this.totalTimeoutMs = totalTimeoutMs;
    this.freshTtlMs = freshTtlMs;
    this.staleTtlMs = staleTtlMs;
    this.keyFn = keyFn;
    this.cache = new Map(); // cacheKey -> { payload, fetchedAt }
  }

  #recordSource(breakerKey, source, ageMs = null) {
    this.registry.metrics.inc("http_responses_total", { key: breakerKey, source });
    if (source === "stale_cache" || source === "default") {
      console.info(JSON.stringify({ event: "http_fallback", key: breakerKey, source, ageMs }));
    }
  }

  #fallback(cacheKey, breakerKey, defaultValue, now) {
    const entry = this.cache.get(cacheKey);
    if (entry) {
      const ageMs = now - entry.fetchedAt;
      if (ageMs <= this.staleTtlMs) {
        this.#recordSource(breakerKey, "stale_cache", ageMs);
        return { data: entry.payload, source: "stale_cache", ageMs };
      }
    }
    if (defaultValue !== undefined && defaultValue !== null) {
      this.#recordSource(breakerKey, "default");
      return { data: defaultValue, source: "default", ageMs: null };
    }
    this.#recordSource(breakerKey, "error");
    throw new CircuitOpenError(`No fallback available for ${breakerKey}`);
  }

  async requestJson(method, url, { cacheKey, defaultValue = null, fetchFn = fetch } = {}) {
    const upperMethod = method.toUpperCase();
    const breakerKey = this.keyFn(upperMethod, url);
    const ckey = cacheKey ?? `${upperMethod}:${url}`;
    const breaker = this.registry.get(breakerKey);
    const now = Date.now();

    const cached = this.cache.get(ckey);
    if (cached && now - cached.fetchedAt <= this.freshTtlMs) {
      const ageMs = now - cached.fetchedAt;
      this.#recordSource(breakerKey, "fresh_cache", ageMs);
      return { data: cached.payload, source: "fresh_cache", ageMs };
    }

    try {
      breaker.beforeCall();
    } catch (err) {
      if (err instanceof CircuitOpenError) {
        return this.#fallback(ckey, breakerKey, defaultValue, now);
      }
      throw err;
    }

    const retryableMethod = ["GET", "HEAD", "OPTIONS"].includes(upperMethod);
    const attemptsAllowed = retryableMethod ? this.maxAttempts : 1;
    const deadline = Date.now() + this.totalTimeoutMs;
    const controller = new AbortController();

    for (let attempt = 0; attempt < attemptsAllowed; attempt += 1) {
      const remainingBeforeAttempt = deadline - Date.now();
      if (remainingBeforeAttempt <= 0) {
        return this.#fallback(ckey, breakerKey, defaultValue, Date.now());
      }

      const perAttemptSignal = AbortSignal.any([
        controller.signal,
        AbortSignal.timeout(Math.min(this.attemptTimeoutMs, remainingBeforeAttempt)),
      ]);

      try {
        const res = await fetchFn(url, { method: upperMethod, signal: perAttemptSignal });
        if (res.status === 429 || res.status >= 500) {
          throw new TransientHTTPError(res.status);
        }
        if (!res.ok) {
          throw new PermanentHTTPError(res.status);
        }

        const payload = await res.json();
        breaker.recordSuccess();
        this.cache.set(ckey, { payload, fetchedAt: Date.now() });
        this.#recordSource(breakerKey, "live", 0);
        return { data: payload, source: "live", ageMs: 0 };
      } catch (err) {
        if (err instanceof PermanentHTTPError) {
          this.#recordSource(breakerKey, "error");
          throw err;
        }

        breaker.recordFailure();
        if (breaker.state === "OPEN" || attempt === attemptsAllowed - 1) {
          return this.#fallback(ckey, breakerKey, defaultValue, Date.now());
        }

        const cap = Math.min(this.maxDelayMs, this.baseDelayMs * 2 ** attempt);
        const delay = Math.random() * cap;
        const remaining = deadline - Date.now();
        if (remaining <= 0) {
          controller.abort(new Error("Deadline exceeded"));
          return this.#fallback(ckey, breakerKey, defaultValue, Date.now());
        }
        await sleep(Math.min(delay, remaining), controller.signal);
      }
    }

    return this.#fallback(ckey, breakerKey, defaultValue, Date.now());
  }
}