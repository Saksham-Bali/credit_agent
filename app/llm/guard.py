"""LLM gateway: rate limiter, provider fallback chain, response cache, per-run call budget, structured output
with one repair attempt. Never rotates other people's keys: one key per provider."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ValidationError

from app.observability import CACHE_HITS, LLM_CALLS, LLM_TOKENS, get_logger
from app.resilience import RunFailure, backoff_delay

log = get_logger(__name__)


@dataclass
class Usage:
    """Per-run usage counters; carried in graph state."""

    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    models: list[str] = field(default_factory=list)
    degraded: list[str] = field(default_factory=list)
    max_calls: int = 12
    last_model: str | None = None

    def to_dict(self) -> dict:
        return {"llm_calls": self.llm_calls, "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
                "models": list(self.models)}


class _Bucket:
    def __init__(self, rpm: int):
        self.interval = 60.0 / max(1, rpm)
        self.next_ok = 0.0
        self.lock = threading.Lock()

    def wait(self, sleep: Callable[[float], None]) -> None:
        with self.lock:
            now = time.monotonic()
            if now < self.next_ok:
                sleep(self.next_ok - now)
                now = self.next_ok
            self.next_ok = now + self.interval


class ResponseCache:
    def __init__(self, path: Path | None):
        self.path = path
        if path is None:
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS llm_cache (k TEXT PRIMARY KEY, v TEXT, created REAL)")

    def _conn(self):
        c = sqlite3.connect(self.path, timeout=5)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=5000")
        return c

    def get(self, key: str):
        if self.path is None:
            return None
        with self._conn() as c:
            row = c.execute("SELECT v FROM llm_cache WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key: str, value) -> None:
        if self.path is None:
            return
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?)", (key, json.dumps(value), time.time()))


def _is_rate_limit(e: Exception) -> bool:
    s = f"{type(e).__name__} {e}".lower()
    return any(k in s for k in ("429", "rate limit", "ratelimit", "resource_exhausted", "quota", "too many requests"))


def _retry_after(e: Exception) -> float | None:
    resp = getattr(e, "response", None)
    try:
        v = resp.headers.get("retry-after") if resp is not None else None
        return float(v) if v else None
    except Exception:
        return None


def _msgs_to_lc(messages: list[dict]):
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

    out = []
    for m in messages:
        r = m["role"]
        if r == "system":
            out.append(SystemMessage(m["content"]))
        elif r == "user":
            out.append(HumanMessage(m["content"]))
        elif r == "assistant":
            out.append(AIMessage(m.get("content") or "", tool_calls=m.get("tool_calls") or []))
        elif r == "tool":
            out.append(ToolMessage(m["content"], tool_call_id=m["tool_call_id"]))
    return out


class LLMGateway:
    """Real gateway. `model_factory(spec)` returns a LangChain chat model (injectable for tests)."""

    def __init__(self, chain: list[str], rpm: int = 10, cache: ResponseCache | None = None,
                 model_factory: Callable | None = None, sleep: Callable[[float], None] = time.sleep,
                 retries: int = 3, max_backoff: float = 20.0, replay_only: bool = False):
        self.chain = [c for c in chain if c]
        self.replay_only = replay_only
        self.rpm = rpm
        self.cache = cache or ResponseCache(None)
        self.model_factory = model_factory or _default_factory
        self.sleep = sleep
        self.retries = retries
        self.max_backoff = max_backoff
        self._models: dict[str, object] = {}
        self._buckets: dict[str, _Bucket] = {}

    def _model(self, spec: str):
        if spec not in self._models:
            self._models[spec] = self.model_factory(spec)
            self._buckets[spec] = _Bucket(self.rpm)
        return self._models[spec]

    def _budget(self, usage: Usage) -> None:
        if usage.llm_calls >= usage.max_calls:
            raise RunFailure("llm_budget_exceeded", f"more than {usage.max_calls} LLM calls")
        usage.llm_calls += 1

    def _account(self, usage: Usage, spec: str, msg) -> None:
        um = getattr(msg, "usage_metadata", None) or {}
        ti, to = int(um.get("input_tokens", 0) or 0), int(um.get("output_tokens", 0) or 0)
        usage.tokens_in += ti
        usage.tokens_out += to
        LLM_TOKENS.labels("in").inc(ti)
        LLM_TOKENS.labels("out").inc(to)
        usage.last_model = spec
        if spec not in usage.models:
            usage.models.append(spec)

    def _call_chain(self, fn: Callable[[object, str], object], usage: Usage):
        """Try each model in the chain: retries with backoff on transient errors, one backoff on 429, then fall
        back. Records fallbacks under usage.degraded."""
        rate_limited_all = True
        last: Exception | None = None
        for i, spec in enumerate(self.chain):
            try:
                model = self._model(spec)
            except RunFailure as e:
                last = e
                rate_limited_all = False
                log.warning("llm_model_unavailable", model=spec, reason=e.reason)
                continue
            provider = spec.split(":")[0]
            backed_off_429 = False
            for attempt in range(self.retries + 1):
                self._buckets[spec].wait(self.sleep)
                try:
                    out = fn(model, spec)
                    LLM_CALLS.labels(provider, spec, "ok").inc()
                    if i > 0 and f"llm_fallback:{spec}" not in usage.degraded:
                        usage.degraded.append(f"llm_fallback:{spec}")
                    return out, spec
                except RunFailure:
                    raise
                except Exception as e:  # provider errors
                    last = e
                    if _is_rate_limit(e):
                        LLM_CALLS.labels(provider, spec, "rate_limited").inc()
                        if not backed_off_429:
                            backed_off_429 = True
                            self.sleep(min(self.max_backoff, backoff_delay(attempt, retry_after=_retry_after(e))))
                            continue
                        break  # second 429 on this model: next provider
                    rate_limited_all = False
                    LLM_CALLS.labels(provider, spec, "error").inc()
                    log.warning("llm_error", model=spec, error=type(e).__name__, msg=str(e)[:200], attempt=attempt)
                    if attempt < self.retries:
                        self.sleep(min(self.max_backoff, backoff_delay(attempt)))
        if last is not None and rate_limited_all:
            raise RunFailure("llm_quota_exhausted", str(last)[:200])
        raise RunFailure("llm_unavailable", str(last)[:200] if last else "no model configured")

    def _replay_miss(self, node: str) -> None:
        if self.replay_only:
            raise RunFailure("offline_cache_miss", f"offline demo: no recorded model response for this {node} step; "
                                                   "use one of the preset requests")

    @staticmethod
    def _key(kind: str, spec_chain: list[str], messages: list[dict], extra: str) -> str:
        blob = json.dumps({"k": kind, "c": spec_chain, "m": messages, "x": extra}, sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()

    # ---- public API ----------------------------------------------------------------------------
    def structured(self, schema: type[BaseModel], messages: list[dict], usage: Usage, node: str = "") -> BaseModel:
        key = self._key("structured:" + schema.__name__, self.chain, messages, json.dumps(schema.model_json_schema()))
        cached = self.cache.get(key)
        if cached is not None:
            CACHE_HITS.labels("llm").inc()
            self._budget(usage)
            return schema.model_validate(cached)
        self._replay_miss(node or "structured")
        lc_msgs = _msgs_to_lc(messages)
        parsed = None
        for _attempt in range(2):  # one repair attempt with the validation error
            self._budget(usage)

            def call(model, spec, _msgs=lc_msgs):
                runnable = model.with_structured_output(schema, include_raw=True)
                return runnable.invoke(_msgs)

            res, spec = self._call_chain(call, usage)
            raw = res.get("raw") if isinstance(res, dict) else None
            if raw is not None:
                self._account(usage, spec, raw)
            parsed = res.get("parsed") if isinstance(res, dict) else res
            err = res.get("parsing_error") if isinstance(res, dict) else None
            if isinstance(parsed, dict):
                try:
                    parsed = schema.model_validate(parsed)
                except ValidationError as ve:
                    err, parsed = ve, None
            if parsed is not None and err is None:
                break
            from langchain_core.messages import HumanMessage

            lc_msgs = lc_msgs + [HumanMessage(f"Your previous output failed validation: {str(err)[:800]}. "
                                              "Return a corrected object that matches the schema exactly.")]
            parsed = None
        if parsed is None:
            raise RunFailure("structured_output_invalid", f"{node}: output failed validation twice")
        self.cache.put(key, parsed.model_dump(mode="json"))
        return parsed

    def text(self, messages: list[dict], usage: Usage) -> str:
        """Plain text completion (used by the leak probe)."""
        key = self._key("text", self.chain, messages, "")
        cached = self.cache.get(key)
        self._budget(usage)
        if cached is not None:
            CACHE_HITS.labels("llm").inc()
            return cached
        self._replay_miss("text")
        lc = _msgs_to_lc(messages)
        msg, spec = self._call_chain(lambda model, spec: model.invoke(lc), usage)
        self._account(usage, spec, msg)
        out = msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
        self.cache.put(key, out)
        return out

    def tool_round(self, messages: list[dict], tools: list[dict], usage: Usage) -> dict:
        """One tool-calling round. Returns {"content": str, "tool_calls": [{"name","args","id"}]}."""
        key = self._key("tools", self.chain, messages, json.dumps(tools, sort_keys=True))
        cached = self.cache.get(key)
        if cached is not None:
            CACHE_HITS.labels("llm").inc()
            self._budget(usage)
            return cached
        self._replay_miss("investigate")
        self._budget(usage)
        lc = _msgs_to_lc(messages)

        def call(model, spec):
            return model.bind_tools(tools).invoke(lc)

        msg, spec = self._call_chain(call, usage)
        self._account(usage, spec, msg)
        out = {"content": msg.content if isinstance(msg.content, str) else json.dumps(msg.content),
               "tool_calls": [{"name": tc["name"], "args": tc.get("args") or {}, "id": tc.get("id") or f"call_{i}"}
                              for i, tc in enumerate(getattr(msg, "tool_calls", []) or [])]}
        bad = getattr(msg, "invalid_tool_calls", None)
        if bad and not out["tool_calls"]:
            raise RunFailure("malformed_tool_calls", "model returned malformed tool calls")
        self.cache.put(key, out)
        return out


def _default_factory(spec: str):
    """Builds a LangChain chat model. Keys come from settings (.env), one key per provider, never rotated."""
    from langchain.chat_models import init_chat_model

    from app.config import get_settings

    s = get_settings()
    provider, _, model = spec.partition(":")
    kwargs: dict = {"temperature": 0, "max_retries": 0}
    if provider == "google_genai":
        if not s.google_api_key:
            raise RunFailure("llm_not_configured", "GOOGLE_API_KEY is not set")
        kwargs["api_key"] = s.google_api_key
    elif provider == "groq":
        if not s.groq_api_key:
            raise RunFailure("llm_not_configured", "GROQ_API_KEY is not set")
        kwargs["api_key"] = s.groq_api_key
    return init_chat_model(model, model_provider=provider, timeout=60, **kwargs)


def build_gateways(settings) -> tuple[LLMGateway, LLMGateway, LLMGateway]:
    """(generator, judge, probe) gateways from env configuration."""
    cache = ResponseCache(settings.var_dir / "llm_cache.db") if settings.llm_cache == "on" else ResponseCache(None)
    gen = LLMGateway([settings.llm_model, settings.fallback_model, settings.local_model], settings.llm_rpm, cache)
    judge = LLMGateway([settings.judge_model or settings.fallback_model, settings.llm_model, settings.local_model],
                       settings.judge_rpm, cache)
    probe = LLMGateway([settings.probe_model or settings.judge_model, settings.llm_model], settings.judge_rpm, cache)
    return gen, judge, probe
