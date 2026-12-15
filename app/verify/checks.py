"""Verification checks V1-V9."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from app.llm import prompts
from app.memo.numbers import citations, fmt_value, literal_numbers, placeholders, render_placeholders
from app.schemas import MetricValue
from app.verify.recompute import check_v6

CODE_CHECKS = ["V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8"]


def llm_texts(state: dict) -> list[tuple[str, str]]:
    """All LLM-written text: (location, text)."""
    out = []
    for k, v in (state.get("memo_draft") or {}).items():
        out.append((f"memo.{k}", str(v)))
    a = state.get("assessment") or {}
    for grp in ("findings", "risks", "mitigants"):
        for i, f in enumerate(a.get(grp, [])):
            out.append((f"{grp}[{i}]", f.get("summary", "")))
    for k in ("notch_rationale", "caution_rationale"):
        if a.get(k):
            out.append((k, a[k]))
    return out


def v1_placeholders(state) -> list[str]:
    metrics, ev = state.get("metrics") or {}, state.get("evidence") or {}
    fails = []
    for loc, txt in llm_texts(state):
        for kind, ident in placeholders(txt):
            if (kind == "m" and ident not in metrics) or (kind == "t" and ident not in ev):
                fails.append(f"{loc}: unknown placeholder {kind}:{ident}")
    return fails


def v2_numbers(state) -> list[str]:
    fails = []
    for loc, txt in llm_texts(state):
        bad = literal_numbers(txt)
        if bad:
            fails.append(f"{loc}: literal numbers {bad[:5]}")
    return fails


def _claims(a: dict):
    for grp in ("findings", "risks", "mitigants"):
        for i, f in enumerate(a.get(grp, [])):
            yield f"{grp}[{i}]", f


def v3_citations(state) -> list[str]:
    ev = state.get("evidence") or {}
    a = state.get("assessment") or {}
    fails = []
    for loc, txt in llm_texts(state):
        for c in citations(txt):
            if c not in ev:
                fails.append(f"{loc}: cites unknown id {c}")
    for loc, f in _claims(a):
        ids = f.get("evidence_ids") or []
        if not ids:
            fails.append(f"{loc}: no citation")
        for i in ids:
            if i not in ev:
                fails.append(f"{loc}: cites unknown id {i}")
    if a.get("notch", 0) != 0 and not any(i[:1] in "PT" and i in ev for i in a.get("notch_evidence_ids", [])):
        fails.append("notch: non-zero notch without P# or T# citation")
    if a.get("going_concern") in ("confirmed_doubt", "hypothetical_mention") and not any(
            i.startswith("P") and i in ev for i in a.get("going_concern_evidence_ids", [])):
        fails.append("going_concern: classification without P# citation")
    return fails


def v4_mandatory(state) -> list[str]:
    a = state.get("assessment") or {}
    ev = state.get("evidence") or {}
    fails = []
    mand = [f["code"] for f in state.get("flags") or [] if f["kind"] == "mandatory"]
    covered = {f.get("flag_code") for _, f in _claims(a) if any(i in ev for i in f.get("evidence_ids") or [])}
    for code in mand:
        if code not in covered:
            fails.append(f"mandatory flag {code} has no finding with evidence")
    gc = a.get("going_concern")
    if "GC_KEYWORD" in mand:
        if gc not in ("confirmed_doubt", "hypothetical_mention") or not any(
                i.startswith("P") for i in a.get("going_concern_evidence_ids", [])):
            fails.append("GC_KEYWORD present: going_concern must be confirmed_doubt or hypothetical_mention with P#")
    elif gc not in ("not_applicable", "not_found"):
        fails.append("no GC_KEYWORD: going_concern must be not_applicable or not_found")
    return fails


def v5_lookahead(state) -> list[str]:
    as_of = date.fromisoformat(state["as_of"])
    fails = []
    for eid, e in (state.get("evidence") or {}).items():
        d = e.get("event_date")
        if d and date.fromisoformat(str(d)[:10]) > as_of:
            fails.append(f"{eid} dated {d} after as_of")
    used = {i for m in (state.get("metrics") or {}).values() for i in m.get("inputs", []) if i.startswith("F")}
    for f in state.get("facts") or []:
        if f["id"] in used and date.fromisoformat(str(f["filed"])[:10]) > as_of:
            fails.append(f"fact {f['id']} filed {f['filed']} after as_of")
    return fails


def v7_policy(state, redecide) -> list[str]:
    """redecide(state) -> Decision dict computed by the pure engine from the same inputs."""
    cur = state.get("decision") or {}
    new = redecide(state)
    fails = []
    for k in ("recommendation", "approval_levels", "final_rating"):
        if cur.get(k) != new.get(k):
            fails.append(f"{k}: {cur.get(k)} != {new.get(k)}")
    if [(c["type"], c.get("level")) for c in cur.get("covenants", [])] != \
            [(c["type"], c.get("level")) for c in new.get("covenants", [])]:
        fails.append("covenants differ")
    if (cur.get("pricing") or {}).get("all_in_rate") != (new.get("pricing") or {}).get("all_in_rate"):
        fails.append("pricing differs")
    if sorted(cur.get("l2_reasons", [])) != sorted(new.get("l2_reasons", [])):
        fails.append("l2 reasons differ")
    return fails


def v8_injection(state) -> list[str]:
    ev = state.get("evidence") or {}
    a = state.get("assessment") or {}
    cited = set()
    for _, txt in llm_texts(state):
        cited.update(citations(txt))
    for _, f in _claims(a):
        cited.update(f.get("evidence_ids") or [])
    cited.update(a.get("notch_evidence_ids", []) + a.get("going_concern_evidence_ids", []) +
                 a.get("caution_evidence_ids", []))
    return [f"quarantined passage {i} cited" for i in sorted(cited)
            if (ev.get(i) or {}).get("data", {}).get("quarantined")]


class JudgeVerdict(BaseModel):
    claim_id: str
    verdict: str  # supported | partial | unsupported
    reason: str = ""


class JudgeOut(BaseModel):
    verdicts: list[JudgeVerdict]


def judge_claims(state: dict) -> list[dict]:
    a = state.get("assessment") or {}
    ev = state.get("evidence") or {}
    claims = []
    for loc, f in _claims(a):
        claims.append({"claim_id": loc, "claim": f.get("summary", ""), "ids": f.get("evidence_ids") or []})
    if a.get("going_concern") in ("confirmed_doubt", "hypothetical_mention"):
        claims.append({"claim_id": "going_concern",
                       "claim": f"Going-concern classification: {a['going_concern']} (confirmed_doubt means substantial "
                                "doubt is stated to exist; hypothetical_mention means it is only described as possible)",
                       "ids": a.get("going_concern_evidence_ids", [])})
    metrics = {k: MetricValue(**v) for k, v in (state.get("metrics") or {}).items()}
    flags = {f["code"]: f for f in state.get("flags") or []}
    found = {loc: f for loc, f in _claims(a)}
    for c in claims:
        c["sources"] = [{"id": i, "text": (ev.get(i) or {}).get("content", "")[:900]} for i in c["ids"] if i in ev]
        # numbers come from code: show the judge the computed values and the code-raised flag behind the claim
        mids = sorted({ident for kind, ident in placeholders(c["claim"]) if kind == "m" and ident in metrics})
        for mid in mids:
            m = metrics[mid]
            c["sources"].append({"id": f"metric:{mid}", "text": f"{mid} = {fmt_value(m)} (computed by code: {m.formula})"})
        fc = (found.get(c["claim_id"]) or {}).get("flag_code")
        if fc in flags:
            c["sources"].append({"id": f"flag:{fc}", "text": f"Raised by code from the computed metrics: "
                                                            f"{flags[fc].get('message', fc)}"})
        c["claim"] = render_placeholders(c["claim"], metrics)
    return claims


def v9_judge(state: dict, judge, usage) -> tuple[list[str], float | None, list[dict], bool]:
    """Returns (failures, groundedness, verdicts, skipped)."""
    claims = judge_claims(state)
    if not claims:
        return [], None, [], True
    lines = []
    for c in claims:
        src = "\n".join(f"[{s['id']}] {prompts.untrusted(s['text'])}" for s in c["sources"]) or "(no sources)"
        lines.append(f"### claim_id: {c['claim_id']}\nClaim: {c['claim']}\nCited texts:\n{src}")
    msgs = [{"role": "system", "content": prompts.JUDGE_SYSTEM},
            {"role": "user", "content": "Judge every claim below. Return one verdict per claim_id.\n\n" +
             "\n\n".join(lines)}]
    out = judge.structured(JudgeOut, msgs, usage, node="judge")
    by_id = {v.claim_id: v for v in out.verdicts}
    verdicts = []
    for c in claims:
        v = by_id.get(c["claim_id"])
        verdict = (v.verdict if v else "unsupported").lower().strip()
        if verdict not in ("supported", "partial", "unsupported"):
            verdict = "unsupported"
        verdicts.append({"claim": c["claim_id"], "verdict": verdict, "reason": v.reason if v else "no verdict"})
    s = sum(1 for v in verdicts if v["verdict"] == "supported")
    p = sum(1 for v in verdicts if v["verdict"] == "partial")
    g = (s + 0.5 * p) / len(verdicts)
    fails = [f"{v['claim']}: unsupported ({v['reason']})" for v in verdicts if v["verdict"] == "unsupported"]
    if g < 0.85 and not fails:
        fails.append(f"groundedness {g:.2f} below 0.85")
    return fails, g, verdicts, False


def run_code_checks(state: dict, redecide) -> dict[str, list[str]]:
    res = {
        "V1": v1_placeholders(state), "V2": v2_numbers(state), "V3": v3_citations(state),
        "V4": v4_mandatory(state), "V5": v5_lookahead(state),
        "V6": check_v6(state.get("metrics") or {}, state.get("facts") or []),
        "V7": v7_policy(state, redecide), "V8": v8_injection(state),
    }
    return {k: v for k, v in res.items() if v}
