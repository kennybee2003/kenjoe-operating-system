async function pollUntilReady(checkFn, { timeoutMs = 10000, maxAttempts = 100 } = {}) {
  const deadline = Date.now() + timeoutMs;
  let attempts = 0;

  while (attempts < maxAttempts && Date.now() < deadline) {
    if (await checkFn()) {
      return true;
    }
    attempts += 1;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }

  return false;
}