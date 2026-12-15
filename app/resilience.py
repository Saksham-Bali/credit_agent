"""Shared retry/backoff helpers and error types."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass


class RunFailure(Exception):
    """A failure that ends the run with a machine-readable reason."""

    def __init__(self, reason: str, message: str = ""):
        super().__init__(message or reason)
        self.reason = reason


class SecForbidden(RunFailure):
    def __init__(self, message: str = "SEC returned 403: check SEC_USER_AGENT"):
        super().__init__("sec_forbidden", message)


class SecUnavailable(RunFailure):
    def __init__(self, message: str = "SEC unavailable"):
        super().__init__("sec_unavailable", message)


class RateUnavailable(RunFailure):
    def __init__(self, message: str = "base rate unavailable"):
        super().__init__("rate_unavailable", message)


def backoff_delay(attempt: int, base: float = 0.5, cap: float = 8.0, retry_after: float | None = None) -> float:
    if retry_after is not None:
        return min(float(retry_after), 60.0)
    return min(cap, base * (2**attempt)) + random.uniform(0, base)


@dataclass
class RetryPolicy:
    attempts: int = 3
    base: float = 0.5
    sleep: Callable[[float], None] = time.sleep


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None
