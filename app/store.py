"""SQLite app data: runs and the append-only audit log (WAL + busy timeout on every connection)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, requester_id TEXT, request_text TEXT, status TEXT, status_reason TEXT,
  created_at TEXT, updated_at TEXT, summary TEXT, result TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, ts TEXT, actor TEXT, event TEXT, details TEXT
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'append-only'); END;
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.path), timeout=5, check_same_thread=False)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=5000")
        c.row_factory = sqlite3.Row
        return c

    def _write(self, sql: str, args: tuple) -> None:
        for attempt in range(2):  # retry once on 'database is locked'
            try:
                with self._lock, self._conn() as c:
                    c.execute(sql, args)
                return
            except sqlite3.OperationalError as e:
                if "locked" not in str(e) or attempt == 1:
                    raise

    def create_run(self, run_id: str, requester_id: str, text: str) -> None:
        t = now()
        self._write("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?)", (run_id, requester_id, text, "running", None, t, t,
                                                                   "{}", "{}"))
        self.audit(run_id, "system", "run_started", {"requester_id": requester_id})

    def update_run(self, run_id: str, status: str, reason: str | None, summary: dict, result: dict) -> None:
        old = self.get_run(run_id)
        self._write("UPDATE runs SET status=?, status_reason=?, updated_at=?, summary=?, result=? WHERE run_id=?",
                    (status, reason, now(), json.dumps(summary, default=str), json.dumps(result, default=str), run_id))
        if old and old["status"] != status:
            self.audit(run_id, "system", "status_changed", {"from": old["status"], "to": status, "reason": reason})

    def get_run(self, run_id: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["summary"] = json.loads(d["summary"] or "{}")
        d["result"] = json.loads(d["result"] or "{}")
        return d

    def list_runs(self, status: str | None = None, limit: int = 100) -> list[dict]:
        with self._conn() as c:
            if status:
                rows = c.execute("SELECT run_id, status, requester_id, created_at, updated_at, summary FROM runs "
                                 "WHERE status=? ORDER BY created_at DESC LIMIT ?", (status, limit)).fetchall()
            else:
                rows = c.execute("SELECT run_id, status, requester_id, created_at, updated_at, summary FROM runs "
                                 "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["summary"] = json.loads(d["summary"] or "{}")
            out.append(d)
        return out

    def mark_interrupted(self) -> int:
        with self._conn() as c:
            ids = [r[0] for r in c.execute("SELECT run_id FROM runs WHERE status='running'").fetchall()]
        for rid in ids:
            self._write("UPDATE runs SET status='failed', status_reason='interrupted_by_restart', updated_at=? "
                        "WHERE run_id=?", (now(), rid))
            self.audit(rid, "system", "status_changed", {"to": "failed", "reason": "interrupted_by_restart"})
        return len(ids)

    def audit(self, run_id: str, actor: str, event: str, details: dict) -> None:
        self._write("INSERT INTO audit_log (run_id, ts, actor, event, details) VALUES (?,?,?,?,?)",
                    (run_id, now(), actor, event, json.dumps(details, default=str)))

    def audit_entries(self, run_id: str | None = None) -> list[dict]:
        with self._conn() as c:
            if run_id:
                rows = c.execute("SELECT * FROM audit_log WHERE run_id=? ORDER BY id", (run_id,)).fetchall()
            else:
                rows = c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 500").fetchall()
        return [{**dict(r), "details": json.loads(r["details"] or "{}")} for r in rows]

    def ping(self) -> bool:
        with self._conn() as c:
            c.execute("SELECT 1")
        return True
