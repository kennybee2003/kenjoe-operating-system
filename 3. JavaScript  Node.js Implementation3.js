const STATE_TO_CODE = {
  CLOSED: 0,
  HALF_OPEN: 1,
  OPEN: 2,
};

class InMemoryMetrics {
  constructor() {
    this.counters = new Map();
    this.gauges = new Map();
  }

  #key(name, labels = {}) {
    const sorted = Object.entries(labels)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, v]) => `${k}=${v}`)
      .join(",");
    return `${name}|${sorted}`;
  }

  incCounter(name, value = 1, labels = {}) {
    const k = this.#key(name, labels);
    this.counters.set(k, (this.counters.get(k) ?? 0) + value);
  }

  setGauge(name, value, labels = {}) {
    const k = this.#key(name, labels);
    this.gauges.set(k, value);
  }
}

function logStateTransition({ breakerName, fromState, toState, failureCount, metrics }) {
  if (fromState === toState) return;

  console.warn(
    JSON.stringify({
      event: "circuit_breaker_transition",
      breaker: breakerName,
      fromState,
      toState,
      failureCount,
      ts: new Date().toISOString(),
    })
  );

  metrics.incCounter("circuit_breaker_transitions_total", 1, {
    breaker: breakerName,
    from: fromState,
    to: toState,
  });
  metrics.setGauge("circuit_breaker_state", STATE_TO_CODE[toState] ?? -1, {
    breaker: breakerName,
  });
}

function recordFallbackOutcome({ breakerName, source, ageMs = null, metrics }) {
  metrics.incCounter("fallback_responses_total", 1, {
    breaker: breakerName,
    source,
  });

  if (source === "stale_cache" || source === "default") {
    console.info(
      JSON.stringify({
        event: "fallback_served",
        breaker: breakerName,
        source,
        ageMs,
      })
    );
  }
}