"""Rendered credit memo. Code-generated tables + LLM narrative with placeholders resolved."""

from __future__ import annotations

from app.memo.numbers import CITATION_GROUP, fmt_value, render_placeholders
from app.schemas import MetricValue

DISCLAIMER = "Educational analysis of public data; not credit advice; Northwind Bank is fictional."


def _m(metrics: dict, k: str) -> MetricValue | None:
    x = metrics.get(k)
    return MetricValue(**x) if isinstance(x, dict) else x


def _cite_links(text: str, evidence: dict) -> str:
    def rep(m):
        ids = [x.strip() for x in m.group(1).split(",")]
        return "[" + ", ".join(f"[{i}](#src-{i})" if i in evidence else i for i in ids) + "]"

    return CITATION_GROUP.sub(rep, text)


def render_memo(state: dict) -> str:
    metrics = {k: _m(state.get("metrics") or {}, k) for k in (state.get("metrics") or {})}
    ev = state.get("evidence") or {}
    req = state.get("request") or {}
    b = state.get("borrower") or {}
    d = state.get("decision") or {}
    a = state.get("assessment") or {}
    draft = state.get("memo_draft") or {}
    name = b.get("alias") if state.get("blind") else b.get("name")
    L = []
    L.append(f"# Credit memo: {name or 'unknown borrower'}")
    L.append(f"As of {state.get('as_of')} | mode {state.get('mode')} | run `{state.get('run_id')}`  ")
    L.append(f"*{DISCLAIMER}*\n")

    L.append("## Request")
    L.append("| Field | Value |\n|---|---|")
    L.append(f"| Borrower | {name} (SIC {b.get('sic')} {b.get('sic_description', '')}, group {b.get('sector_group')}) |")
    L.append(f"| Facility | {req.get('facility_type', '').replace('_', ' ')} |")
    L.append(f"| Amount | {fmt_value(metrics.get('facility_amount'))} |")
    L.append(f"| Tenor | {fmt_value(metrics.get('tenor_years'))} |")
    L.append(f"| Purpose | {req.get('purpose') or 'not stated'} |")
    if req.get("notes"):
        L.append(f"| Notes | {', '.join(req['notes'])} |")
    L.append("")

    def narrative(title, key):
        txt = draft.get(key)
        if txt:
            L.append(f"## {title}")
            L.append(_cite_links(render_placeholders(txt, metrics), ev) + "\n")

    narrative("Executive summary", "executive_summary")
    narrative("Business overview", "business_overview")

    L.append("## Financial summary")
    L.append("| Metric | TTM / latest |\n|---|---|")
    for k in ("revenue_ttm", "ebitda_ttm", "ebitda_margin", "revenue_growth", "total_debt", "cash", "cfo_ttm",
              "fcf_ttm", "altman_z2", "financials_age_days"):
        L.append(f"| {k} | {fmt_value(metrics.get(k))} |")
    L.append("")
    L.append("## Policy checks")
    L.append("| Check | Metric | Actual | Limit | Result |\n|---|---|---|---|---|")
    for c in d.get("checks", []):
        actual = fmt_value(metrics.get(c["metric_id"])) if c.get("metric_id") in metrics else (
            "" if c.get("actual") is None else f"{c['actual']}")
        mref = metrics.get(c.get("metric_id"))
        if c.get("limit") is None:
            lim = ""
        elif mref is not None:
            lim = fmt_value(MetricValue(id="lim", value=c["limit"], unit=mref.unit, formula=""))
        else:
            lim = f"{c['limit']:g}"
        L.append(f"| {c['code']} | {c.get('metric_id') or ''} | {actual} | {lim} | {'pass' if c['passed'] else 'FAIL'} |")
    L.append("")
    narrative("Financial analysis", "financial_analysis")
    narrative("Risks and mitigants", "risks_and_mitigants")

    L.append("## Rating")
    if d:
        L.append(f"Base rating {d['base_rating']} (scorecard points {(state.get('scorecard') or {}).get('total')}), "
                 f"notch {d['notch']:+d} ({a.get('notch_reason_code', 'none')}), final rating **{d['final_rating']}**.\n")
    L.append("## Structure")
    for c in d.get("covenants", []):
        if c["type"] == "reporting":
            L.append(f"- Reporting: {c['text']}")
        else:
            unit = "usd" if c["unit"] == "usd" else "x"
            lvl = fmt_value(MetricValue(id="c", value=c["level"], unit=unit, formula=""))
            head = "" if c.get("headroom") is None else f", headroom {c['headroom'] * 100:.0f}%"
            L.append(f"- {c['text']}: {lvl}{head}")
    p = d.get("pricing")
    if p:
        L.append(f"- Pricing: {p['base_series']} ({p['base_date']}, {p['base_rate'] * 100:.2f}%) [R1] + "
                 f"{p['spread'] * 100:.2f}% = {p['all_in_rate'] * 100:.2f}%")
    else:
        L.append("- Pricing: not priced")
    for c in d.get("conditions", []):
        L.append(f"- Condition: {c}")
    L.append("")
    narrative("Structure rationale", "structure_rationale")

    L.append("## Recommendation")
    if d:
        L.append(f"**{d['recommendation'].replace('_', ' ')}** (policy recommendation: "
                 f"{d['policy_recommendation'].replace('_', ' ')}).")
        for label, key in (("Hard declines", "hard_declines"), ("Refer reasons", "refer_reasons"),
                           ("Exceptions", "exceptions")):
            if d.get(key):
                L.append(f"- {label}: {', '.join(d[key])}")
    L.append("")
    narrative("Recommendation rationale", "recommendation_rationale")

    L.append("## Approvals")
    if d:
        L.append(f"Required: {', '.join(d['approval_levels'])}" +
                 (f"; L2 reasons: {', '.join(d['l2_reasons'])}" if d.get("l2_reasons") else ""))
    for r in state.get("reviews") or []:
        L.append(f"- {r['level']} {r['reviewer_id']}: {r['decision']}" + (f" ({r['comment']})" if r.get("comment") else ""))
    if state.get("booking"):
        bk = state["booking"]
        L.append(f"- Booking: {bk.get('facility_id') or 'NOT BOOKED: ' + str(bk.get('error'))}")
    v = state.get("verification") or {}
    L.append(f"\nVerification: **{v.get('status', 'skipped')}**" +
             (f"; failures: {v.get('failures')}" if v.get("failures") else "") +
             (f"; groundedness {v['groundedness']:.2f}" if v.get("groundedness") is not None else ""))
    if state.get("degraded"):
        L.append(f"\nDegraded data: {', '.join(state['degraded'])}")

    L.append("\n## Sources")
    cited = set()
    for txt in draft.values():
        for g in CITATION_GROUP.findall(str(txt)):
            cited.update(x.strip() for x in g.split(","))
    for f in a.get("findings", []) + a.get("risks", []) + a.get("mitigants", []):
        cited.update(f.get("evidence_ids", []))
    cited.add("R1")
    for eid in sorted(cited, key=lambda x: (x[0], int(x[1:]) if x[1:].isdigit() else 0)):
        e = ev.get(eid)
        if not e:
            continue
        src = e.get("source_url") or ""
        link = f"[{src}]({src})" if src.startswith("http") else src
        L.append(f"- <a id=\"src-{eid}\"></a>**{eid}** ({e['kind']}, {e.get('event_date') or 'n/a'}): {link}")
    L.append("\nMetric formulas: " + "; ".join(f"{k} = {m.formula}" for k, m in metrics.items()
                                               if k in ("ebitda_ttm", "leverage_pf", "coverage_pf", "current_ratio",
                                                        "fcf_to_debt", "altman_z2")))
    return "\n".join(L)
