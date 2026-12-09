class NonRetryableError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "NonRetryableError";
    this.status = status;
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

async function retryAsync(
  fn,
  {
    maxAttempts = 5,
    baseDelayMs = 250,
    maxDelayMs = 10_000,
    totalTimeoutMs = 30_000,
    shouldRetry = (err) => !(err instanceof NonRetryableError),
  } = {}
) {
  if (maxAttempts < 1) {
    throw new Error("maxAttempts must be at least 1");
  }

  const deadline = Date.now() + totalTimeoutMs;
  const controller = new AbortController();

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    try {
      return await fn({ attempt, signal: controller.signal });
    } catch (err) {
      if (attempt === maxAttempts - 1 || !shouldRetry(err)) {
        throw err;
      }

      const cap = Math.min(maxDelayMs, baseDelayMs * 2 ** attempt);
      const jitteredDelay = Math.random() * cap;

      const remaining = deadline - Date.now();
      if (remaining <= 0) {
        controller.abort(new Error("Retry deadline exceeded"));
        throw new Error("Retry deadline exceeded", { cause: err });
      }

      await sleep(Math.min(jitteredDelay, remaining), controller.signal);
    }
  }
}

// Example usage with HTTP status filtering:
async function fetchWithRetry(url, options = {}) {
  return retryAsync(async ({ signal }) => {
    const res = await fetch(url, { ...options, signal });
    if (res.ok) return res;

    if (res.status === 429 || res.status >= 500) {
      throw new Error(`Transient HTTP ${res.status}`);
    }
    throw new NonRetryableError(`Permanent HTTP ${res.status}`, res.status);
  });
}