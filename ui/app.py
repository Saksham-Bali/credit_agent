"""Reviewer UI. Talks only to the API. Run: streamlit run ui/app.py"""

from __future__ import annotations

import os
import sys
import time
from datetime import date

import httpx
import streamlit as st

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.config import get_settings  # noqa: E402

_S = get_settings()
API = os.environ.get("API_BASE_URL") or _S.api_base_url
KEY = os.environ.get("API_KEY") or _S.api_key
ACCESS = os.environ.get("ACCESS_CODE") or _S.access_code
DISCLAIMER = "Educational analysis of public data; not credit advice; Northwind Bank is fictional."
REVIEWERS = {"L1": ["officer_a", "officer_b"], "L2": ["senior_x", "senior_y"]}

st.set_page_config(page_title="Northwind credit desk", layout="wide")


def api(method: str, path: str, **kw):
    try:
        r = httpx.request(method, f"{API}{path}", headers={"X-API-Key": KEY}, timeout=120, **kw)
    except httpx.HTTPError as e:
        st.error(f"API unreachable: {e}")
        return None, None
    try:
        body = r.json()
    except ValueError:
        body = r.text
    return r.status_code, body


if ACCESS and st.session_state.get("ok") is not True:
    code = st.text_input("Access code", type="password")
    if code and code == ACCESS:
        st.session_state["ok"] = True
        st.rerun()
    st.stop()

st.sidebar.title("Northwind credit desk")
page = st.sidebar.radio("Page", ["New request", "Request detail", "Review queue", "Audit log", "Evaluation"])
st.sidebar.caption(DISCLAIMER)

if page == "New request":
    st.header("New credit request")
    _, demo = api("GET", "/v1/demo/presets")
    offline = isinstance(demo, dict) and demo.get("offline_demo")
    as_of = None
    if offline:
        st.info("Offline demo mode: runs on frozen SEC/FRED data with recorded model responses (no API keys or "
                "internet needed). Choose one of the prepared requests.")
        labels = {p["label"]: p for p in demo["presets"]}
        choice = st.selectbox("Request", list(labels))
        text = labels[choice]["text"]
        st.text_area("Request text", value=text, height=90, disabled=True)
        st.caption(f"Assessed as of {labels[choice]['as_of']}")
    else:
        text = st.text_area("Request", height=140, value="Target Corporation has asked for a $50 million, three-year "
                            "revolving credit facility for working capital. Assess it under our policy, propose "
                            "covenants and pricing, and draft the credit memo.")
        use_date = st.checkbox("Assess as of a past date")
        as_of = st.date_input("As-of date", value=date.today()) if use_date else None
    if st.button("Submit", type="primary"):
        code, body = api("POST", "/v1/credit-requests", json={"request_text": text, "requester_id": "rm_demo",
                                                              **({"as_of_date": as_of.isoformat()} if as_of else {})})
        if code == 202:
            st.session_state["run_id"] = body["run_id"]
            ph = st.empty()
            for _ in range(240):
                c, b = api("GET", f"/v1/credit-requests/{body['run_id']}")
                ph.info(f"Run {body['run_id']}: {b.get('status') if isinstance(b, dict) else b}")
                if isinstance(b, dict) and b.get("status") != "running":
                    break
                time.sleep(1.5)
            st.success("Open 'Request detail' to review.")
        else:
            st.error(f"{code}: {body}")

elif page == "Request detail":
    st.header("Request detail")
    _, runs = api("GET", "/v1/runs")
    ids = [r["run_id"] for r in (runs or {}).get("runs", [])] if isinstance(runs, dict) else []
    default = ids.index(st.session_state["run_id"]) if st.session_state.get("run_id") in ids else 0
    rid = st.selectbox("Run", ids, index=default if ids else None,
                       format_func=lambda i: next((f"{i} - {r['status']} - {r['summary'].get('borrower')}"
                                                   for r in runs["runs"] if r["run_id"] == i), i))
    if rid:
        _, r = api("GET", f"/v1/credit-requests/{rid}")
        s = r.get("summary") or {}
        c1, c2, c3, c4 = st.columns(4)
        for col, label, val in ((c1, "Status", r["status"]), (c2, "Recommendation", s.get("recommendation")),
                                (c3, "Final rating", s.get("final_rating")), (c4, "Verification", s.get("verification"))):
            col.caption(label)
            col.markdown(f"**{str(val if val is not None else '-').replace('_', ' ')}**")
        if r.get("status_reason"):
            st.caption(f"Reason: {r['status_reason']}")
        if s.get("clarification"):
            st.warning("Clarification needed: " + " ".join(s["clarification"].get("questions", [])))
            for c in s["clarification"].get("candidates", []):
                st.write(f"- {c['name']} ({c['ticker']})")
        if s.get("l2_reasons"):
            st.info("L2 required: " + ", ".join(s["l2_reasons"]))
        if s.get("degraded"):
            st.warning("Degraded data: " + ", ".join(s["degraded"]))
        tabs = st.tabs(["Memo", "Flags and checks", "Verification", "Investigation trace", "Review"])
        payload = s.get("review_payload") or {}
        cd = r.get("credit_decision") or {}
        with tabs[0]:
            code, memo = api("GET", f"/v1/credit-requests/{rid}/memo")
            st.markdown(memo if code == 200 else "_No memo yet._", unsafe_allow_html=True)
        with tabs[1]:
            st.json({"flags": payload.get("flags") or cd.get("flags"),
                     "checks": (payload.get("decision") or cd.get("decision") or {}).get("checks")}, expanded=False)
        with tabs[2]:
            st.json(payload.get("verification") or cd.get("verification") or {})
        with tabs[3]:
            _, tr = api("GET", f"/v1/credit-requests/{rid}/trace")
            if isinstance(tr, dict):
                st.subheader("Tools the agent chose")
                st.table([{k: t.get(k) for k in ("round", "tool", "args", "result_ids", "error")} for t in tr["tool_log"]]
                         or [{"tool": "none"}])
                st.subheader("Node timings")
                st.table([{k: t.get(k) for k in ("node", "duration_ms", "llm_calls", "tokens_in", "tokens_out",
                                                 "model", "error")} for t in tr["trace"]])
        with tabs[4]:
            status = r["status"]
            if status not in ("awaiting_l1", "awaiting_l2"):
                st.write(f"No review pending (status {status}).")
            else:
                level = "L1" if status == "awaiting_l1" else "L2"
                st.subheader(f"{level} review")
                reviewer = st.selectbox("Reviewer", REVIEWERS[level])
                choices = ["approve", "decline", "refer"] + (["edit"] if level == "L1" else ["send_back"])
                decision = st.radio("Decision", choices, horizontal=True)
                comment = st.text_input("Comment")
                note = st.text_area("Exception note (needed to approve a refer/decline recommendation, 30+ chars)") \
                    if level == "L1" else None
                edits = None
                if decision == "edit":
                    amt = st.number_input("New amount (USD, <= requested, >= 5,000,000)", min_value=5_000_000.0,
                                          step=5_000_000.0)
                    tenor = st.number_input("New tenor (years)", min_value=1, max_value=5, value=3)
                    cond = st.text_input("Add a condition (optional)")
                    edits = {"amount_usd": amt, "tenor_years": int(tenor), "add_conditions": [cond] if cond else []}
                if st.button("Submit review", type="primary"):
                    code, body = api("POST", f"/v1/credit-requests/{rid}/reviews",
                                     json={"level": level, "decision": decision, "reviewer_id": reviewer,
                                           "comment": comment, "exception_note": note or None, "edits": edits})
                    if code == 200:
                        st.success(f"New status: {body['status']}")
                    else:
                        st.error(f"{code}: {body.get('detail') if isinstance(body, dict) else body}")

elif page == "Review queue":
    st.header("Review queues")
    for level in ("L1", "L2"):
        _, q = api("GET", f"/v1/review-queue?level={level}")
        st.subheader(level)
        rows = (q or {}).get("runs", []) if isinstance(q, dict) else []
        st.table([{"run_id": r["run_id"], "borrower": r["summary"].get("borrower"),
                   "recommendation": r["summary"].get("recommendation"), "updated": r["updated_at"]} for r in rows]
                 or [{"run_id": "empty"}])

elif page == "Audit log":
    st.header("Audit log")
    rid = st.text_input("Filter by run id")
    _, a = api("GET", "/v1/audit" + (f"?run_id={rid}" if rid else ""))
    st.dataframe((a or {}).get("entries", []) if isinstance(a, dict) else [], use_container_width=True)

else:
    st.header("Evaluation report")
    p = os.path.join(os.path.dirname(__file__), "..", "eval", "reports", "latest.md")
    st.markdown(open(p, encoding="utf-8").read() if os.path.exists(p) else "_No report yet: run python -m eval.report_")
