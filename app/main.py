"""FastAPI service. Run with ONE Uvicorn worker: per-run locks and background tasks live in memory."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import date

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from app.config import get_settings, project_root
from app.graph.review_rules import ReviewError
from app.observability import configure_logging, get_logger
from app.runner import Runner
from app.schemas import ReviewDecision
from app.store import Store

log = get_logger(__name__)


class NewRequest(BaseModel):
    request_text: str = Field(min_length=1, max_length=4000)
    requester_id: str = Field(default="rm_demo", min_length=1, max_length=64)
    as_of_date: date | None = None


def los_booker(base_url: str):
    def book(payload: dict, key: str) -> dict:
        r = httpx.post(f"{base_url}/facilities", json=payload, headers={"Idempotency-Key": key}, timeout=10)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict) or "facility_id" not in data:
            raise ValueError("malformed LOS response")
        return {"facility_id": data["facility_id"]}

    return book


def default_components(settings):
    from app.data.provider import build_live_provider
    from app.graph.build import build_graph, sqlite_checkpointer
    from app.graph.state import Deps
    from app.knowledge.policy_search import get_policy_index
    from app.llm.guard import build_gateways

    gen, judge, _ = build_gateways(settings)
    pidx = get_policy_index(project_root() / "kb", settings.chroma_dir)
    store = Store(settings.db_path)
    graph = build_graph(sqlite_checkpointer(settings.checkpoint_path))
    booker = los_booker(settings.los_base_url)

    def deps_factory(case=None):
        return Deps(provider=build_live_provider(settings), llm=gen, judge=judge, policy_index=pidx,
                    index_cache_dir=settings.cache_dir / "filing_index", book_fn=booker,
                    max_llm_calls=settings.max_llm_calls_per_run)

    return graph, store, deps_factory, pidx


def create_app(components=None) -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if components:
            graph, store, deps_factory, pidx = components()
        elif settings.offline_demo:
            from app.demo import offline_components

            graph, store, deps_factory, pidx = offline_components(settings)
            log.info("offline_demo_mode", note="preset requests only; snapshots and recorded model responses")
        else:
            graph, store, deps_factory, pidx = default_components(settings)
        n = store.mark_interrupted()
        if n:
            log.warning("runs_marked_interrupted", count=n)
        app.state.store = store
        app.state.runner = Runner(graph, store, deps_factory, settings.run_timeout_seconds)
        app.state.policy_index = pidx
        yield

    app = FastAPI(title="Credit underwriting agent (educational)", version="0.1.0", lifespan=lifespan)
    hits: dict[str, deque] = defaultdict(deque)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        rid = uuid.uuid4().hex[:12]
        if int(request.headers.get("content-length") or 0) > 8192:
            return JSONResponse({"detail": "request body too large"}, status_code=413, headers={"request_id": rid})
        key = request.headers.get("x-api-key")
        if key and request.method == "POST" and request.url.path.startswith("/v1"):  # polling GETs not limited
            q = hits[key]
            now = time.monotonic()
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= settings.rate_limit_per_minute:
                return JSONResponse({"detail": "rate limit exceeded"}, status_code=429, headers={"request_id": rid})
            q.append(now)
        try:
            resp = await call_next(request)
        except Exception as e:
            log.error("unhandled", error=repr(e)[:300], request_id=rid)
            resp = JSONResponse({"detail": "internal error"}, status_code=500)
        resp.headers["request_id"] = rid
        return resp

    def auth(x_api_key: str | None = Header(default=None)):
        if not x_api_key or x_api_key != settings.api_key:
            raise HTTPException(401, "missing or invalid X-API-Key")

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(request: Request):
        checks = {}
        try:
            checks["db"] = request.app.state.store.ping()
        except Exception:
            checks["db"] = False
        checks["policy_index"] = request.app.state.policy_index is not None
        try:
            checks["los"] = httpx.get(f"{settings.los_base_url}/healthz", timeout=2).status_code == 200
        except Exception:
            checks["los"] = False
        from app.data.provider import sec_identity_ok

        checks["sec_user_agent"] = sec_identity_ok(settings.sec_user_agent)
        checks["llm_configured"] = bool(settings.llm_model and (settings.google_api_key or settings.groq_api_key))
        checks["fred_key"] = bool(settings.fred_api_key)
        checks["offline_demo"] = settings.offline_demo
        ok = checks["db"] and checks["policy_index"]
        return JSONResponse({"ready": ok, "checks": checks}, status_code=200 if ok else 503)

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/v1/credit-requests", status_code=202, dependencies=[Depends(auth)])
    async def create(req: NewRequest, request: Request):
        if settings.offline_demo:
            from app.demo import preset_for_text

            preset = preset_for_text(req.request_text)
            if preset is None:
                raise HTTPException(422, "Offline demo mode: choose one of the preset requests (GET /v1/demo/presets)")
            rid = await request.app.state.runner.start(preset["text"], req.requester_id, preset["as_of"],
                                                       preset["snapshot"])
            return {"run_id": rid, "status": "running"}
        rid = await request.app.state.runner.start(req.request_text, req.requester_id,
                                                   req.as_of_date.isoformat() if req.as_of_date else None)
        return {"run_id": rid, "status": "running"}

    def _get(request: Request, run_id: str) -> dict:
        r = request.app.state.store.get_run(run_id)
        if not r:
            raise HTTPException(404, "run not found")
        return r

    @app.get("/v1/credit-requests/{run_id}", dependencies=[Depends(auth)])
    def get_run(run_id: str, request: Request):
        r = _get(request, run_id)
        return {"run_id": run_id, "status": r["status"], "status_reason": r["status_reason"],
                "created_at": r["created_at"], "updated_at": r["updated_at"], "summary": r["summary"],
                "credit_decision": r["result"] or None}

    @app.get("/v1/credit-requests/{run_id}/memo", dependencies=[Depends(auth)])
    def memo(run_id: str, request: Request):
        _get(request, run_id)
        st = request.app.state.runner.state(run_id)
        if not st.get("memo_markdown"):
            raise HTTPException(404, "no memo for this run")
        return PlainTextResponse(st["memo_markdown"], media_type="text/markdown")

    @app.get("/v1/credit-requests/{run_id}/trace", dependencies=[Depends(auth)])
    def trace(run_id: str, request: Request):
        _get(request, run_id)
        st = request.app.state.runner.state(run_id)
        return {"trace": st.get("trace") or [], "tool_log": st.get("tool_log") or []}

    @app.get("/v1/review-queue", dependencies=[Depends(auth)])
    def queue(request: Request, level: str = Query("L1", pattern="^L[12]$")):
        status = "awaiting_l1" if level == "L1" else "awaiting_l2"
        return {"level": level, "runs": request.app.state.store.list_runs(status)}

    @app.get("/v1/demo/presets", dependencies=[Depends(auth)])
    def presets():
        from app.demo import PRESETS

        return {"offline_demo": settings.offline_demo,
                "presets": [{k: p[k] for k in ("id", "label", "text", "as_of")} for p in PRESETS]}

    @app.get("/v1/runs", dependencies=[Depends(auth)])
    def runs(request: Request):
        return {"runs": request.app.state.store.list_runs()}

    @app.post("/v1/credit-requests/{run_id}/reviews", dependencies=[Depends(auth)])
    async def submit_review(run_id: str, rd: ReviewDecision, request: Request):
        _get(request, run_id)
        try:
            return await request.app.state.runner.review(run_id, rd.model_dump(mode="json"))
        except ReviewError as e:
            raise HTTPException(e.code, e.message)
        except TimeoutError:
            raise HTTPException(504, "review processing timed out")

    @app.get("/v1/audit", dependencies=[Depends(auth)])
    def audit(request: Request, run_id: str | None = None):
        return {"entries": request.app.state.store.audit_entries(run_id)}

    return app


app = create_app()
