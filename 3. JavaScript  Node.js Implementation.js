class CircuitOpenError extends Error {
  constructor(message = "Circuit breaker is OPEN") {
    super(message);
    this.name = "CircuitOpenError";
  }
}

class NonRetryableError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "NonRetryableError";
    this.status = status;
  }
}

class CircuitBreaker {
  constructor({
    failureThreshold = 5,
    recoveryTimeoutMs = 15_000,
    halfOpenSuccessThreshold = 2,
  } = {}) {
    this.failureThreshold = failureThreshold;
    this.recoveryTimeoutMs = recoveryTimeoutMs;
    this.halfOpenSuccessThreshold = halfOpenSuccessThreshold;
    this.state = "CLOSED";
    this.failureCount = 0;
    this.halfOpenSuccesses = 0;
    this.openedAt = 0;
  }

  refreshState() {
    if (this.state === "OPEN" && Date.now() - this.openedAt >= this.recoveryTimeoutMs) {
      this.state = "HALF_OPEN";
      this.halfOpenSuccesses = 0;
    }
  }

  beforeCall() {
    this.refreshState();
    if (this.state === "OPEN") {
      throw new CircuitOpenError();
    }
  }

  recordSuccess() {
    this.refreshState();
    if (this.state === "HALF_OPEN") {
      this.halfOpenSuccesses += 1;
      if (this.halfOpenSuccesses >= this.halfOpenSuccessThreshold) {
        this.state = "CLOSED";
        this.failureCount = 0;
        this.halfOpenSuccesses = 0;
      }
    } else {
      this.failureCount = 0;
    }
  }

  recordFailure() {
    this.refreshState();
    if (this.state === "HALF_OPEN") {
      this.state = "OPEN";
      this.openedAt = Date.now();
      this.failureCount = this.failureThreshold;
      return;
    }

    this.failureCount += 1;
    if (this.failureCount >= this.failureThreshold) {
      this.state = "OPEN";
      this.openedAt = Date.now();
    }
  }
}

function sleep(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      return reject(signal.reason ?? new DOMException("Aborted", "AbortError"));
    }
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

async function executeWithBreakerAndRetry(
  fn,
  breaker,
  {
    maxAttempts = 3,
    baseDelayMs = 200,
    maxDelayMs = 5_000,
    totalTimeoutMs = 10_000,
    shouldRetry = (err) => !(err instanceof NonRetryableError),
  } = {}
) {
  const deadline = Date.now() + totalTimeoutMs;
  const controller = new AbortController();

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    breaker.beforeCall();

    try {
      const value = await fn({ attempt, signal: controller.signal });
      breaker.recordSuccess();
      return value;
    } catch (err) {
      if (!shouldRetry(err)) {
        throw err;
      }

      breaker.recordFailure();

      if (breaker.state === "OPEN" || attempt === maxAttempts - 1) {
        throw err;
      }

      const cap = Math.min(maxDelayMs, baseDelayMs * 2 ** attempt);
      const delay = Math.random() * cap;
      const remaining = deadline - Date.now();
      if (remaining <= 0) {
        controller.abort(new Error("Retry deadline exceeded"));
        throw new Error("Retry deadline exceeded", { cause: err });
      }

      await sleep(Math.min(delay, remaining), controller.signal);
    }
  }
}