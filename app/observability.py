"""Structured logging and Prometheus metrics."""

from __future__ import annotations

import logging
import sys

import structlog
from prometheus_client import Counter, Histogram

_configured = False


def configure_logging(level: str = "INFO") -> None:
    global _configured
    if _configured:
        return
    logging.basicConfig(stream=sys.stdout, level=level.upper(), format="%(message)s")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        cache_logger_on_first_use=True,
    )
    _configured = True


def get_logger(name: str = "credit-agent"):
    return structlog.get_logger(name)


RUNS_TOTAL = Counter("runs_total", "Runs by final status", ["status"])
RUN_DURATION = Histogram("run_duration_seconds", "Automated run duration")
LLM_CALLS = Counter("llm_calls_total", "LLM calls", ["provider", "model", "outcome"])
LLM_TOKENS = Counter("llm_tokens_total", "LLM tokens", ["direction"])
TOOL_CALLS = Counter("tool_calls_total", "Investigation tool calls", ["tool", "outcome"])
SEC_REQUESTS = Counter("sec_requests_total", "SEC HTTP requests", ["endpoint", "status"])
CACHE_HITS = Counter("cache_hits_total", "Cache hits", ["cache"])
REVIEWS = Counter("reviews_total", "Reviews", ["level", "decision"])


def redact_user_agent(ua: str) -> str:
    """Never log the full SEC user agent (it contains a contact email)."""
    if not ua:
        return ""
    return ua.split(" ")[0] + " <redacted>"
