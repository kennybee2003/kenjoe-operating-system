import { describe, it } from "node:test";
import assert from "node:assert/strict";

class CircuitOpenError extends Error {
  constructor(message = "Circuit breaker is OPEN") {
    super(message);
    this.name = "CircuitOpenError";
  }
}

class ClockedBreaker {
  constructor(clockFn, { failureThreshold = 2, recoveryTimeoutMs = 10_000 } = {}) {
    this.clock = clockFn;
    this.failureThreshold = failureThreshold;
    this.recoveryTimeoutMs = recoveryTimeoutMs;
    this.state = "CLOSED";
    this.failures = 0;
    this.openedAt = 0;
  }

  refresh() {
    if (this.state === "OPEN" && this.clock() - this.openedAt >= this.recoveryTimeoutMs) {
      this.state = "HALF_OPEN";
    }
  }

  beforeCall() {
    this.refresh();
    if (this.state === "OPEN") throw new CircuitOpenError();
  }

  recordSuccess() {
    this.state = "CLOSED";
    this.failures = 0;
  }

  recordFailure() {
    this.refresh();
    if (this.state === "HALF_OPEN") {
      this.state = "OPEN";
      this.openedAt = this.clock();
      return;
    }
    this.failures += 1;
    if (this.failures >= this.failureThreshold) {
      this.state = "OPEN";
      this.openedAt = this.clock();
    }
  }
}

class ClockedRegistry {
  constructor(clockFn, factory, { idleTtlMs = 60_000, sweepIntervalMs = 10_000 } = {}) {
    this.clock = clockFn;
    this.factory = factory;
    this.idleTtlMs = idleTtlMs;
    this.sweepIntervalMs = sweepIntervalMs;
    this.entries = new Map();
    this.lastSweep = clockFn();
  }

  sweep(now) {
    const cutoff = now - this.idleTtlMs;
    for (const [k, entry] of this.entries.entries()) {
      if (entry.lastSeen < cutoff) this.entries.delete(k);
    }
    this.lastSweep = now;
  }

  get(key) {
    const now = this.clock();
    if (now - this.lastSweep >= this.sweepIntervalMs) this.sweep(now);
    const existing = this.entries.get(key);
    if (existing) {
      existing.lastSeen = now;
      return existing.breaker;
    }
    const breaker = this.factory(key);
    this.entries.set(key, { breaker, lastSeen: now });
    return breaker;
  }

  cleanupIdle() {
    this.sweep(this.clock());
  }
}

class ClockedFallback {
  constructor(clockFn, breaker, { freshTtlMs = 10_000, staleTtlMs = 40_000, defaultValue = null } = {}) {
    this.clock = clockFn;
    this.breaker = breaker;
    this.freshTtlMs = freshTtlMs;
    this.staleTtlMs = staleTtlMs;
    this.defaultValue = defaultValue;
    this.entry = null;
  }

  fallback(now) {
    if (this.entry && now - this.entry.fetchedAt <= this.staleTtlMs) {
      return { value: this.entry.value, source: "stale_cache" };
    }
    if (this.defaultValue !== null) {
      return { value: this.defaultValue, source: "default" };
    }
    throw new CircuitOpenError();
  }

  async call(fn) {
    const now = this.clock();
    if (this.entry && now - this.entry.fetchedAt <= this.freshTtlMs) {
      return { value: this.entry.value, source: "fresh_cache" };
    }

    try {
      this.breaker.beforeCall();
    } catch (err) {
      if (err instanceof CircuitOpenError) return this.fallback(now);
      throw err;
    }

    try {
      const value = await fn();
      this.breaker.recordSuccess();
      this.entry = { value, fetchedAt: this.clock() };
      return { value, source: "live" };
    } catch {
      this.breaker.recordFailure();
      return this.fallback(this.clock());
    }
  }
}

describe("Resilience unit tests", () => {
  it("isolates open breakers per key", () => {
    let now = 1_000;
    const reg = new ClockedRegistry(
      () => now,
      () => new ClockedBreaker(() => now, { failureThreshold: 2, recoveryTimeoutMs: 30_000 })
    );

    const bad = reg.get("key-a");
    const good = reg.get("key-b");

    bad.beforeCall();
    bad.recordFailure();
    bad.beforeCall();
    bad.recordFailure();

    assert.equal(bad.state, "OPEN");
    assert.throws(() => bad.beforeCall(), CircuitOpenError);

    good.beforeCall();
    good.recordSuccess();
    assert.equal(good.state, "CLOSED");
  });

  it("evicts idle breakers while preserving active ones", () => {
    let now = 1_000;
    let creations = 0;
    const reg = new ClockedRegistry(
      () => now,
      () => {
        creations += 1;
        return new ClockedBreaker(() => now);
      },
      { idleTtlMs: 50_000, sweepIntervalMs: 10_000 }
    );

    reg.get("ephemeral");
    now += 30_000;
    reg.get("steady");
    now += 25_000; // ephemeral idle 55s, steady idle 25s
    reg.cleanupIdle();

    assert.equal(reg.entries.has("ephemeral"), false);
    assert.equal(reg.entries.has("steady"), true);

    reg.get("ephemeral");
    assert.equal(creations, 3);
  });

  it("serves fresh, then stale cache when open, then falls back or throws", async () => {
    let now = 1_000;
    const breaker = new ClockedBreaker(() => now, { failureThreshold: 1, recoveryTimeoutMs: 60_000 });
    const fb = new ClockedFallback(() => now, breaker, {
      freshTtlMs: 10_000,
      staleTtlMs: 25_000,
    });

    assert.deepEqual(await fb.call(async () => "payload-1"), { value: "payload-1", source: "live" });

    now += 5_000;
    assert.deepEqual(
      await fb.call(async () => {
        throw new Error("should not run");
      }),
      { value: "payload-1", source: "fresh_cache" }
    );

    now += 10_000; // t=1015, age=15s (stale window)
    breaker.beforeCall();
    breaker.recordFailure();
    assert.deepEqual(
      await fb.call(async () => {
        throw new Error("down");
      }),
      { value: "payload-1", source: "stale_cache" }
    );

    now += 15_000; // t=1030, age=30s > 25s staleTtlMs
    await assert.rejects(
      () =>
        fb.call(async () => {
          throw new Error("down");
        }),
      CircuitOpenError
    );
  });
});