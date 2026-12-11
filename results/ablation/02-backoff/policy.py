"""Gateway reliability policy — THIS is the file you edit (Parts B and C).

The frozen gateway (vlab/gateway.py) imports this module and calls the hooks
below on every request. The starter version runs, but it is naive on purpose:
no retry, no circuit breaker, no per-tenant limit, no load shedding. Measure
it first (`make baseline`, `make chaos`), then improve one hook at a time and
measure again. Keep every change you can justify with a number.

Rules: standard library only; do not import from vlab/; keep hook signatures.
"""

from __future__ import annotations

import random
import threading
import time


CONFIG = {
    "primary_model": "main-large",
    "fallback_model": None,
    "max_attempts": 2,
    "request_timeout_s": 10.0,

    # Part C - unchanged
    "max_inflight": 1000,
    "tenant_rate_per_s": 1000.0,
    "tenant_burst": 1000,

    # Part B - circuit breaker
    "breaker_failure_threshold": 5,
    "breaker_reset_s": 2.0,
}


# --------------------------------------------------
# B1 - Retry with exponential backoff and full jitter
# --------------------------------------------------

def backoff_delay(
    attempt: int,
    retry_after_s: float | None,
    rng: random.Random,
) -> float:
    base = 0.05
    cap = 0.25

    upper = min(
        cap,
        base * 2 ** max(0, attempt - 1),
    )

    delay = rng.uniform(0.0, upper)

    # Respect provider Retry-After.
    if retry_after_s is not None:
        delay = max(delay, retry_after_s)

    return delay


def is_retryable(status: int) -> bool:
    return status in {
        408,  # Request Timeout
        429,  # Too Many Requests
        500,  # Internal Server Error
        502,  # Bad Gateway
        503,  # Service Unavailable
        504,  # Gateway Timeout
    }


# --------------------------------------------------
# B2 - Thread-safe circuit breaker
# --------------------------------------------------

class CircuitBreaker:
    def __init__(self, failure_threshold: int, reset_s: float):
        self.failure_threshold = failure_threshold
        self.reset_s = reset_s
        self.state = "closed"

    def allow(self) -> bool:
        return True

    def record(self, success: bool) -> None:
        pass


# --------------------------------------------------
# C1 - Per-tenant token bucket
# TODO: CP3
# --------------------------------------------------

class TokenBucket:

    def __init__(self, rate_per_s: float, burst: int):
        self.rate_per_s = rate_per_s
        self.burst = burst
        self.lock = threading.Lock()

    def allow(self) -> bool:
        return True


# --------------------------------------------------
# C2 - Admission control / load shedding
# TODO: CP3
# --------------------------------------------------

def should_shed(
    inflight: int,
    recent_p95_ttft_ms: float | None,
) -> bool:
    return False


def now() -> float:
    return time.monotonic()
