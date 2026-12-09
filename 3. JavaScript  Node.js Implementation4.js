class CircuitBreakerRegistry {
  constructor(
    factory,
    {
      idleTtlMs = 300_000,
      maxKeys = 10_000,
      sweepIntervalMs = 30_000,
    } = {}
  ) {
    if (typeof factory !== "function") {
      throw new TypeError("factory must be a function");
    }
    if (idleTtlMs <= 0) {
      throw new RangeError("idleTtlMs must be positive");
    }
    if (maxKeys !== null && maxKeys < 1) {
      throw new RangeError("maxKeys must be at least 1");
    }

    this.factory = factory;
    this.idleTtlMs = idleTtlMs;
    this.maxKeys = maxKeys;
    this.sweepIntervalMs = sweepIntervalMs;
    this.entries = new Map(); // key -> { breaker, lastSeen }
    this.lastSweep = Date.now();
  }

  #evictExpired(now) {
    const cutoff = now - this.idleTtlMs;
    let evicted = 0;
    for (const [key, entry] of this.entries.entries()) {
      if (entry.lastSeen < cutoff) {
        this.entries.delete(key);
        evicted += 1;
      }
    }
    this.lastSweep = now;
    return evicted;
  }

  #evictOldestIfFull() {
    if (this.maxKeys === null || this.entries.size < this.maxKeys) {
      return;
    }
    // Map preserves insertion order; delete earliest entry or scan oldest lastSeen
    let oldestKey = null;
    let oldestTime = Infinity;
    for (const [key, entry] of this.entries.entries()) {
      if (entry.lastSeen < oldestTime) {
        oldestTime = entry.lastSeen;
        oldestKey = key;
      }
    }
    if (oldestKey !== null) {
      this.entries.delete(oldestKey);
    }
  }

  get(key) {
    const now = Date.now();
    if (now - this.lastSweep >= this.sweepIntervalMs) {
      this.#evictExpired(now);
    }

    const existing = this.entries.get(key);
    if (existing) {
      existing.lastSeen = now;
      return existing.breaker;
    }

    this.#evictOldestIfFull();
    const breaker = this.factory(key);
    this.entries.set(key, { breaker, lastSeen: now });
    return breaker;
  }

  cleanupIdle() {
    return this.#evictExpired(Date.now());
  }

  get size() {
    return this.entries.size;
  }
}