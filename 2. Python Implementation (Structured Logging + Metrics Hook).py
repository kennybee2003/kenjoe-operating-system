import json
import logging
import time
from dataclasses import dataclass
from typing import Callable, Generic, Optional, Protocol, TypeVar

T = TypeVar("T")
logger = logging.getLogger("resilience")


class MetricsRecorder(Protocol):
    def inc_counter(self, name: str, value: int = 1, *, labels: Optional[dict[str, str]] = None) -> None: ...
    def set_gauge(self, name: str, value: float, *, labels: Optional[dict[str, str]] = None) -> None: ...


class InMemoryMetrics:
    """Simple collector for tests, local debugging, or custom exporters."""

    def __init__(self) -> None:
        self.counters: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}
        self.gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}

    def inc_counter(self, name: str, value: int = 1, *, labels: Optional[dict[str, str]] = None) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        self.counters[key] = self.counters.get(key, 0) + value

    def set_gauge(self, name: str, value: float, *, labels: Optional[dict[str, str]] = None) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        self.gauges[key] = value


STATE_TO_CODE = {"CLOSED": 0.0, "HALF_OPEN": 1.0, "OPEN": 2.0}


def log_state_transition(
    breaker_name: str,
    from_state: str,
    to_state: str,
    failure_count: int,
    metrics: MetricsRecorder,
) -> None:
    if from_state == to_state:
        return

    payload = {
        "event": "circuit_breaker_transition",
        "breaker": breaker_name,
        "from_state": from_state,
        "to_state": to_state,
        "failure_count": failure_count,
        "ts": time.time(),
    }
    logger.warning(json.dumps(payload))
    metrics.inc_counter(
        "circuit_breaker_transitions_total",
        1,
        labels={"breaker": breaker_name, "from": from_state, "to": to_state},
    )
    metrics.set_gauge(
        "circuit_breaker_state",
        STATE_TO_CODE.get(to_state, -1.0),
        labels={"breaker": breaker_name},
    )


@dataclass
class InstrumentedFallbackResult(Generic[T]):
    value: T
    source: str
    age_seconds: Optional[float] = None


def record_fallback_outcome(
    breaker_name: str,
    source: str,
    metrics: MetricsRecorder,
    *,
    age_seconds: Optional[float] = None,
) -> None:
    metrics.inc_counter(
        "fallback_responses_total",
        1,
        labels={"breaker": breaker_name, "source": source},
    )
    if source in ("stale_cache", "default"):
        logger.info(
            json.dumps(
                {
                    "event": "fallback_served",
                    "breaker": breaker_name,
                    "source": source,
                    "age_seconds": age_seconds,
                }
            )
        )