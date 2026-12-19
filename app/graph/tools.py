"""Evidence registry helpers and the investigation tools. Tools never raise."""

from __future__ import annotations

import hashlib
from datetime import date

from app.data.submissions import filing_index_url
from app.knowledge.filing_search import build_or_load
from app.knowledge.injection import QUARANTINE_TEXT
from app.observability import TOOL_CALLS
from app.schemas import Evidence

ITEMS = ["1", "1A", "7", "7A", "8", "9A", "10Q_MDA", "any"]

TOOL_SPECS = [
    {"type": "function", "function": {
        "name": "search_filing",
        "description": "Keyword search over the borrower's latest 10-K (and latest 10-Q MD&A for item 10Q_MDA) filed on "
                       "or before the as-of date. Returns up to 4 passages with evidence ids (P#).",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "specific search phrase, e.g. 'liquidity and capital resources'"},
            "item": {"type": "string", "enum": ITEMS, "description": "10-K item to search, or 'any'"},
            "k": {"type": "integer", "description": "number of passages (max 4)"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "get_debt_maturities",
        "description": "Debt maturity buckets from the latest annual balance sheet compared with cash. Returns a "
                       "summary computed by code and evidence ids (F#).",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "search_policy",
        "description": "Search Northwind Bank's credit policy, precedents and memo guide. Returns passages (Q#).",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}, "k": {"type": "integer", "description": "max 3"}},
            "required": ["query"]}}},
]


class Work:
    """Mutable working copy of the evidence-related parts of the state."""

    def __init__(self, state: dict):
        self.evidence: dict[str, dict] = dict(state.get("evidence") or {})
        self.next_ids: dict[str, int] = dict(state.get("next_ids") or {"P": 1, "Q": 1, "T": 1})
        self.quarantined = set(state.get("quarantined") or [])
        self.state = state
        self.keys = {e["data"].get("key"): eid for eid, e in self.evidence.items() if e.get("data", {}).get("key")}

    def _new_id(self, prefix: str) -> str:
        n = self.next_ids.get(prefix, 1)
        self.next_ids[prefix] = n + 1
        return f"{prefix}{n}"

    def add(self, prefix: str, ev: dict, key: str | None = None) -> str:
        if key and key in self.keys:
            return self.keys[key]
        eid = ev.get("id") or self._new_id(prefix)
        ev["id"] = eid
        if key:
            ev.setdefault("data", {})["key"] = key
            self.keys[key] = eid
        self.evidence[eid] = Evidence(**ev).model_dump(mode="json")
        return eid

    def updates(self) -> dict:
        return {"evidence": self.evidence, "next_ids": self.next_ids}


def filing_index(deps, state: dict, form_key: str):
    ref = (state.get("filing_refs") or {}).get(form_key)
    if not ref:
        return None, None
    cache = deps.extra.setdefault("indexes", {})
    if ref["accession"] in cache:
        return cache[ref["accession"]], ref
    cik = state["borrower"]["cik"]
    secs = deps.provider.sections(cik, ref["accession"], ref["form"])
    idx = build_or_load(secs, {"accession": ref["accession"], "form": ref["form"], "filed": ref["filing_date"]},
                        deps.index_cache_dir)
    cache[ref["accession"]] = idx
    return idx, ref


def register_passage(w: Work, deps, state: dict, p: dict, ref: dict) -> tuple[str, str, bool]:
    key = f"{ref['accession']}:{p['item']}:{p['chunk_index']}"
    quarantined = key in w.quarantined
    text = QUARANTINE_TEXT if quarantined else p["text"]
    if state.get("blind") and deps.scrubber is not None and not quarantined:
        text = deps.scrubber.scrub(text)
    cik = state["borrower"]["cik"]
    eid = w.add("P", {"kind": "filing_passage", "event_date": ref["filing_date"],
                      "source_url": filing_index_url(cik, ref["accession"]), "content": text,
                      "data": {"form": ref["form"], "item": p["item"], "chunk": p["chunk_index"],
                               "accn": ref["accession"], "quarantined": quarantined}}, key)
    return eid, text, quarantined


def search_filing(w: Work, deps, state: dict, query: str, item: str = "any", k: int = 4) -> dict:
    if item not in ITEMS:
        item = "any"
    form_key = "10-Q" if item == "10Q_MDA" else "10-K"
    idx, ref = filing_index(deps, state, form_key)
    if idx is None:
        return {"error": f"no {form_key} filed on or before the as-of date", "retryable": False}
    out, withheld = [], 0
    for p in idx.search(query, item=item, k=k):
        if f"{ref['accession']}:{p['item']}:{p['chunk_index']}" in w.quarantined:
            withheld += 1  # quarantined passages are never shown to the model, so they cannot be cited
            continue
        eid, text, _ = register_passage(w, deps, state, p, ref)
        out.append({"id": eid, "form": ref["form"], "item": p["item"], "filed": ref["filing_date"], "text": text})
    res: dict = {"passages": out}
    if withheld:
        res["note"] = f"{withheld} passage(s) withheld: quarantined for instruction-like text"
    return res


def search_policy(w: Work, deps, state: dict, query: str, k: int = 3) -> dict:
    out = []
    for c in deps.policy_index.search(query, k=min(int(k or 3), 3)):
        key = "Q:" + hashlib.sha1((c["doc"] + c["section"] + c["text"]).encode()).hexdigest()[:16]
        eid = w.add("Q", {"kind": "policy_passage", "event_date": None, "source_url": f"kb/{c['doc']}",
                          "content": c["text"], "data": {"doc": c["doc"], "section": c["section"],
                                                         "untrusted_instruction": bool(c.get("untrusted_instruction"))}},
                    key)
        out.append({"id": eid, "doc": c["doc"], "section": c["section"], "text": c["text"],
                    "untrusted_instruction": bool(c.get("untrusted_instruction"))})
    return {"passages": out}


def get_debt_maturities(w: Work, deps, state: dict) -> dict:
    m = state.get("metrics") or {}
    buckets = [b for b in ("maturities_y1", "maturities_y2", "maturities_y3", "maturities_y4", "maturities_y5",
                           "maturities_after_y5") if b in m and m[b]["value"] is not None]
    if not buckets:
        return {"error": "no debt maturity schedule reported in XBRL", "retryable": False}
    ev_ids = sorted({i for b in buckets for i in m[b]["inputs"] if i.startswith("F")})
    m12, cash = (m.get("maturities_next_12m") or {}).get("value"), (m.get("cash") or {}).get("value")
    if m12 is None or cash is None:
        summary = "maturities_next_12m or cash not available"
    elif m12 > cash:
        summary = "maturities_next_12m exceeds cash"
    else:
        summary = "cash covers maturities_next_12m"
    names = {"maturities_y1": "next_12m", "maturities_y2": "year_2", "maturities_y3": "year_3",
             "maturities_y4": "year_4", "maturities_y5": "year_5", "maturities_after_y5": "after_year_5"}
    return {"balance_sheet_date": (state.get("scorecard") or {}).get("annual_bs_date"),
            "buckets": [names[b] for b in buckets],
            "values": {names[b]: "{{m:" + b + "}}" for b in buckets}, "summary": summary, "evidence_ids": ev_ids}


def run_tool(name: str, args: dict, w: Work, deps, state: dict) -> dict:
    try:
        if name == "search_filing":
            res = search_filing(w, deps, state, str(args.get("query", ""))[:200], str(args.get("item", "any")),
                                int(args.get("k", 4) or 4))
        elif name == "search_policy":
            res = search_policy(w, deps, state, str(args.get("query", ""))[:200], int(args.get("k", 3) or 3))
        elif name == "get_debt_maturities":
            res = get_debt_maturities(w, deps, state)
        else:
            res = {"error": f"unknown tool {name}", "retryable": False}
    except Exception as e:  # tools never raise
        res = {"error": f"{type(e).__name__}: {str(e)[:200]}", "retryable": True}
    TOOL_CALLS.labels(name, "error" if "error" in res else "ok").inc()
    return res


def fact_evidence(w: Work, fact: dict, cik: int) -> str:
    content = (f"{fact['tag']} {fact.get('start') or ''}..{fact['end']} = {fact['value']:,.0f} USD "
               f"({fact['form']}, filed {fact['filed']})")
    return w.add("F", {"id": fact["id"], "kind": "xbrl_fact", "event_date": fact["filed"],
                       "source_url": filing_index_url(cik, fact["accn"]), "content": content,
                       "data": {"tag": fact["tag"], "accn": fact["accn"], "value": fact["value"],
                                "start": fact.get("start"), "end": fact["end"]}})


def as_date(s) -> date:
    return s if isinstance(s, date) else date.fromisoformat(str(s))
