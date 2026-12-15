"""SEC EDGAR HTTP client: user agent, <=8 req/s limiter, retries, disk cache with stale fallback."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from app.observability import SEC_REQUESTS, get_logger, redact_user_agent
from app.resilience import SecForbidden, SecUnavailable, backoff_delay, parse_retry_after

log = get_logger(__name__)

TTL_TICKERS = 24 * 3600
TTL_SUBMISSIONS = 6 * 3600
TTL_FACTS = 24 * 3600
TTL_FOREVER = None


class _Limiter:
    def __init__(self, rps: float):
        self.min_interval = 1.0 / rps
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._last + self.min_interval - now
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()


class SecClient:
    def __init__(
        self,
        user_agent: str,
        cache_dir: Path,
        rps: float = 8.0,
        timeout: float = 20.0,
        retries: int = 3,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not user_agent or "@" not in user_agent:
            raise ValueError("SEC_USER_AGENT must contain a name and a contact email")
        self.user_agent = user_agent
        self.cache_dir = Path(cache_dir) / "sec"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.retries = retries
        self.sleep = sleep
        self._limiter = _Limiter(rps)
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
        )
        log.info("sec_client_ready", user_agent=redact_user_agent(user_agent))

    # ---- cache -------------------------------------------------------------------------------
    def _cache_path(self, url: str, suffix: str) -> Path:
        return self.cache_dir / (hashlib.sha256(url.encode()).hexdigest()[:32] + suffix)

    def _read_cache(self, url: str, suffix: str, ttl: float | None) -> tuple[object | None, bool]:
        p = self._cache_path(url, suffix)
        if not p.exists():
            return None, False
        age = time.time() - p.stat().st_mtime
        fresh = ttl is None or (ttl > 0 and age < ttl)
        raw = p.read_text(encoding="utf-8")
        return (json.loads(raw) if suffix == ".json" else raw), fresh

    def _write_cache(self, url: str, suffix: str, data: object) -> None:
        p = self._cache_path(url, suffix)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(data) if suffix == ".json" else str(data), encoding="utf-8")
        tmp.replace(p)

    # ---- fetch -------------------------------------------------------------------------------
    def _fetch(self, url: str, endpoint: str) -> httpx.Response:
        last_err = "unknown"
        for attempt in range(self.retries + 1):
            self._limiter.wait()
            try:
                resp = self._client.get(url)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                SEC_REQUESTS.labels(endpoint, "error").inc()
                last_err = f"{type(e).__name__}"
                if attempt < self.retries:
                    self.sleep(backoff_delay(attempt))
                continue
            SEC_REQUESTS.labels(endpoint, str(resp.status_code)).inc()
            if resp.status_code == 403:
                log.error("sec_forbidden", hint="check SEC_USER_AGENT", url=url)
                raise SecForbidden()
            if resp.status_code == 429 or resp.status_code >= 500:
                last_err = f"HTTP {resp.status_code}"
                if attempt < self.retries:
                    self.sleep(backoff_delay(attempt, retry_after=parse_retry_after(resp.headers.get("Retry-After"))))
                continue
            if resp.status_code == 404:
                raise SecUnavailable(f"not found: {url}")
            resp.raise_for_status()
            return resp
        raise SecUnavailable(f"SEC request failed after retries: {last_err}")

    def get_json(self, url: str, ttl: float | None, endpoint: str = "json") -> tuple[dict, bool]:
        """Return (data, degraded). degraded=True when a stale cache entry was used."""
        cached, fresh = self._read_cache(url, ".json", ttl)
        if cached is not None and fresh:
            return cached, False  # type: ignore[return-value]
        try:
            resp = self._fetch(url, endpoint)
            try:
                data = resp.json()
            except (json.JSONDecodeError, ValueError):
                raise SecUnavailable("malformed JSON from SEC")
            if not isinstance(data, dict | list):
                raise SecUnavailable("malformed JSON from SEC")
            self._write_cache(url, ".json", data)
            return data, False  # type: ignore[return-value]
        except SecForbidden:
            raise
        except SecUnavailable:
            if cached is not None:
                log.warning("sec_stale_cache_used", url=url)
                return cached, True  # type: ignore[return-value]
            raise

    def get_text(self, url: str, endpoint: str = "archive") -> str:
        cached, _ = self._read_cache(url, ".txt", None)
        if cached is not None:
            return cached  # type: ignore[return-value]
        resp = self._fetch(url, endpoint)
        text = resp.text
        self._write_cache(url, ".txt", text)
        return text

    def close(self) -> None:
        self._client.close()
