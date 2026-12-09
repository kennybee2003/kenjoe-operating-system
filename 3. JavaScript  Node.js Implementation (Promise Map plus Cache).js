class SingleFlightCache {
  constructor({ freshTtlMs = 15_000, staleTtlMs = 120_000 } = {}) {
    this.freshTtlMs = freshTtlMs;
    this.staleTtlMs = staleTtlMs;
    this.cache = new Map(); // key -> { value, fetchedAt }
    this.inflight = new Map(); // key -> Promise<{ data, source, ageMs }>
  }

  #staleFallback(key, now, defaultValue = null) {
    const entry = this.cache.get(key);
    if (entry) {
      const ageMs = now - entry.fetchedAt;
      if (ageMs <= this.staleTtlMs) {
        return { data: entry.value, source: "stale_cache", ageMs };
      }
    }
    if (defaultValue !== null && defaultValue !== undefined) {
      return { data: defaultValue, source: "default", ageMs: null };
    }
    return null;
  }

  async getOrFetch(key, fetchFn, { defaultValue = null } = {}) {
    const now = Date.now();
    const cached = this.cache.get(key);
    if (cached && now - cached.fetchedAt <= this.freshTtlMs) {
      const ageMs = now - cached.fetchedAt;
      return { data: cached.value, source: "fresh_cache", ageMs };
    }

    let promise = this.inflight.get(key);
    if (!promise) {
      promise = (async () => {
        try {
          const value = await fetchFn();
          this.cache.set(key, { value, fetchedAt: Date.now() });
          return { data: value, source: "live", ageMs: 0 };
        } catch (err) {
          const fallback = this.#staleFallback(key, Date.now(), defaultValue);
          if (fallback) {
            return fallback;
          }
          throw err;
        } finally {
          if (this.inflight.get(key) === promise) {
            this.inflight.delete(key);
          }
        }
      })();

      this.inflight.set(key, promise);
    }

    return promise;
  }
}