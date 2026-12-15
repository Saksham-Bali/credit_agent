"""FRED base-rate client: SOFR on/after 2018-04-03, otherwise DGS3MO."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

import httpx

from app.observability import get_logger
from app.resilience import RateUnavailable, backoff_delay

log = get_logger(__name__)

SOFR_START = date(2018, 4, 3)
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


@dataclass
class RateObs:
    series: str
    obs_date: date
    value: float  # fraction, e.g. 0.0531
    source_url: str
    degraded: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        d["obs_date"] = self.obs_date.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> RateObs:
        return cls(d["series"], date.fromisoformat(d["obs_date"]), float(d["value"]), d["source_url"],
                   bool(d.get("degraded", False)))


def series_for(as_of: date) -> str:
    return "SOFR" if as_of >= SOFR_START else "DGS3MO"


def pick_observation(observations: list[dict], as_of: date) -> tuple[date, float] | None:
    best = None
    for o in observations:
        try:
            d = date.fromisoformat(o["date"])
        except (KeyError, ValueError):
            continue
        v = o.get("value")
        if d > as_of or v in (None, ".", ""):
            continue
        try:
            fv = float(v)
        except ValueError:
            continue
        if best is None or d > best[0]:
            best = (d, fv)
    return best


class FredClient:
    def __init__(self, api_key: str, cache_dir: Path, transport: httpx.BaseTransport | None = None,
                 retries: int = 3, sleep: Callable[[float], None] = time.sleep):
        self.api_key = api_key
        self.cache_dir = Path(cache_dir) / "fred"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.retries = retries
        self.sleep = sleep
        self._client = httpx.Client(timeout=20, transport=transport)

    def _cache_file(self, series: str) -> Path:
        return self.cache_dir / f"{series}.json"

    def _load_cache(self, series: str) -> dict:
        p = self._cache_file(series)
        return json.loads(p.read_text()) if p.exists() else {}

    def _save_cache(self, series: str, as_of: date, obs: RateObs) -> None:
        c = self._load_cache(series)
        c[as_of.isoformat()] = obs.to_dict()
        self._cache_file(series).write_text(json.dumps(c))

    def _from_cache(self, series: str, as_of: date) -> RateObs | None:
        c = self._load_cache(series)
        if as_of.isoformat() in c:
            return RateObs.from_dict(c[as_of.isoformat()])
        # last cached observation on or before as_of
        best = None
        for v in c.values():
            o = RateObs.from_dict(v)
            if o.obs_date <= as_of and (best is None or o.obs_date > best.obs_date):
                best = o
        return best

    def _fetch(self, series: str, as_of: date) -> RateObs:
        if not self.api_key:
            raise RateUnavailable("FRED_API_KEY not set")
        params = {
            "series_id": series, "api_key": self.api_key, "file_type": "json",
            "observation_start": (as_of - timedelta(days=14)).isoformat(),
            "observation_end": as_of.isoformat(),
        }
        last = "unknown"
        for attempt in range(self.retries + 1):
            try:
                r = self._client.get(FRED_URL, params=params)
                if r.status_code == 429 or r.status_code >= 500:
                    last = f"HTTP {r.status_code}"
                    raise httpx.HTTPStatusError(last, request=r.request, response=r)
                r.raise_for_status()
                data = r.json()
                picked = pick_observation(data.get("observations", []), as_of)
                if picked is None:
                    raise RateUnavailable(f"no {series} observation on or before {as_of}")
                d, v = picked
                return RateObs(series, d, v / 100.0, f"https://fred.stlouisfed.org/series/{series}")
            except RateUnavailable:
                raise
            except (httpx.HTTPError, ValueError) as e:
                last = type(e).__name__
                if attempt < self.retries:
                    self.sleep(backoff_delay(attempt))
        raise RateUnavailable(f"FRED failed: {last}")

    def base_rate(self, as_of: date) -> RateObs:
        series = series_for(as_of)
        try:
            obs = self._fetch(series, as_of)
            self._save_cache(series, as_of, obs)
            return obs
        except RateUnavailable as e:
            cached = self._from_cache(series, as_of) or self._from_cache("DGS3MO", as_of)
            if cached is not None:
                log.warning("fred_cache_used", reason=str(e))
                cached.degraded = True
                return cached
            raise
