"""Mock loan origination system: idempotent facility booking plus fault injection."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel

DB = Path(os.environ.get("LOS_DB", "./var/los.db"))
_lock = threading.Lock()
FAULTS: dict[str, dict] = {}


def conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB), timeout=5, check_same_thread=False)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=5000")
    c.execute("CREATE TABLE IF NOT EXISTS facilities (facility_id TEXT PRIMARY KEY, idem_key TEXT UNIQUE, cik INTEGER, "
              "body TEXT, created REAL)")
    return c


class Fault(BaseModel):
    endpoint: str
    mode: str  # error_500 | timeout | malformed
    count: int = 1


app = FastAPI(title="Mock loan origination system")


def _maybe_fault(endpoint: str):
    f = FAULTS.get(endpoint)
    if not f or f["count"] <= 0:
        return None
    f["count"] -= 1
    if f["mode"] == "error_500":
        return JSONResponse({"detail": "injected failure"}, status_code=500)
    if f["mode"] == "timeout":
        time.sleep(12)
        return JSONResponse({"detail": "slow"}, status_code=504)
    if f["mode"] == "malformed":
        return PlainTextResponse("{not json", status_code=200)
    return None


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/admin/faults")
def set_fault(f: Fault):
    FAULTS[f.endpoint] = f.model_dump()
    return {"ok": True, "faults": FAULTS}


@app.post("/facilities")
async def create_facility(request: Request, idempotency_key: str = Header(...)):
    fault = _maybe_fault("/facilities")
    if fault is not None:
        return fault
    body = await request.json()
    with _lock, conn() as c:
        row = c.execute("SELECT facility_id, body FROM facilities WHERE idem_key=?", (idempotency_key,)).fetchone()
        if row:
            return JSONResponse({"facility_id": row[0], **json.loads(row[1])}, status_code=200)
        n = c.execute("SELECT COUNT(*) FROM facilities").fetchone()[0]
        fid = f"FAC-{10001 + n}"
        c.execute("INSERT INTO facilities VALUES (?,?,?,?,?)", (fid, idempotency_key, body.get("cik"),
                                                               json.dumps(body), time.time()))
    return JSONResponse({"facility_id": fid, **body}, status_code=201)


@app.get("/facilities/{facility_id}")
def get_facility(facility_id: str):
    with conn() as c:
        row = c.execute("SELECT facility_id, body FROM facilities WHERE facility_id=?", (facility_id,)).fetchone()
    if not row:
        raise HTTPException(404, "not found")
    return {"facility_id": row[0], **json.loads(row[1])}


@app.get("/facilities")
def list_facilities(cik: int | None = None):
    with conn() as c:
        q = "SELECT facility_id, body FROM facilities" + (" WHERE cik=?" if cik else "")
        rows = c.execute(q, (cik,) if cik else ()).fetchall()
    return {"facilities": [{"facility_id": r[0], **json.loads(r[1])} for r in rows]}
