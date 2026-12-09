import asyncio
import random
import time
from typing import Callable, TypeVar

T = TypeVar("T")


class NonRetryableError(Exception):
    """Raised when an operation fails permanently and should not be retried."""


def retry_sync(
    fn: Callable[[], T],
    *,
    max_attempts: int = 5,
    base_delay: float = 0.25,
    max_delay: float = 10.0,
    total_timeout: float = 30.0,
    retryable_exceptions: tuple[type[Exception], ...] = (TimeoutError, ConnectionError),
) -> T:
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    deadline = time.monotonic() + total_timeout

    for attempt in range(max_attempts):
        try:
            return fn()
        except NonRetryableError:
            raise
        except retryable_exceptions:
            if attempt == max_attempts - 1:
                raise

            # Exponential cap + full jitter
            cap = min(max_delay, base_delay * (2 ** attempt))
            sleep_for = random.uniform(0.0, cap)

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Retry deadline exceeded")
            time.sleep(min(sleep_for, remaining))

    raise RuntimeError("Unreachable")


async def retry_async(
    fn: Callable[[], T],
    *,
    max_attempts: int = 5,
    base_delay: float = 0.25,
    max_delay: float = 10.0,
    total_timeout: float = 30.0,
    retryable_exceptions: tuple[type[Exception], ...] = (TimeoutError, ConnectionError),
) -> T:
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    deadline = time.monotonic() + total_timeout

    for attempt in range(max_attempts):
        try:
            return await fn()
        except NonRetryableError:
            raise
        except retryable_exceptions:
            if attempt == max_attempts - 1:
                raise

            cap = min(max_delay, base_delay * (2 ** attempt))
            sleep_for = random.uniform(0.0, cap)

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Retry deadline exceeded")
            await asyncio.sleep(min(sleep_for, remaining))

    raise RuntimeError("Unreachable")