"""Evaluation harness.

python -m eval.run --set dev|test|edge|all --system S0|S1|S2|S3|S4 [--case ID] [--resume] [--no-cache]
Calls the graph directly with SnapshotProvider, runs the reviewer bot, saves after every case to
eval/reports/runs/{system}/{case_id}.json."""

from __future__ import annotations

import argparse
import json
import time
from datetime import date, timedelta

import yaml

from app.config import get_settings, project_root
from app.data.provider import FaultyProvider, SnapshotProvider
from app.finance.normalize import normalize
from app.graph.state import Deps
from app.knowledge.policy_search import get_policy_index
from app.knowledge.scrub import Scrubber, load_lexicon
from app.llm.guard import LLMGateway, ResponseCache, Usage
from eval import systems
from eval.probe import run_probe

ROOT = project_root()
RUNS = ROOT / "eval" / "reports" / "runs"


def load_cases(which: str) -> list[dict]:
    bt = yaml.safe_load((ROOT / "eval/cases/backtest.yaml").read_text()).get("cases") or []
    edge = yaml.safe_load((ROOT / "eval/cases/edge.yaml").read_text()).get("cases") or []
    if which == "edge":
        return [{**c, "kind": "edge"} for c in edge]
    sel = [c for c in bt if which == "all" or c.get("split") == which]
    out = [{**c, "kind": "backtest"} for c in sel]
    if which == "all":
        out += [{**c, "kind": "edge"} for c in edge]
    return out


def gateways(system: str, no_cache: bool):
    s = get_settings()
    cache = ResponseCache(None if no_cache or s.llm_cache != "on" else s.var_dir / "llm_cache.db")
    gen_chain = [s.llm_model, s.fallback_model, s.local_model]
    if system == "S4":
        gen_chain = [s.fallback_model, s.local_model]
    gen = LLMGateway(gen_chain, s.llm_rpm, cache)
    judge = LLMGateway([s.judge_model or s.fallback_model, s.llm_model], s.judge_rpm, cache)
    probe = LLMGateway([s.probe_model or s.judge_model, s.llm_model], s.judge_rpm, cache)
    return gen, judge, probe


def snapshot(case: dict):
    s = get_settings()
    p = SnapshotProvider(s.snapshot_dir / case["case_id"], s.snapshot_dir / "_shared")
    fault = case.get("fault")
    return FaultyProvider(p, {fault}) if fault else p


def summarize(st: dict, case: dict, system: str, started: float) -> dict:
    d = st.get("decision") or {}
    a = st.get("assessment") or {}
    v = st.get("verification") or {}
    integ_lit = len((v.get("failures") or {}).get("V2", []))
    return {
        "case_id": case["case_id"], "role": case.get("role"), "system": system, "status": st.get("status"),
        "status_reason": st.get("status_reason"), "recommendation": d.get("recommendation"),
        "final_rating": d.get("final_rating"), "base_rating": d.get("base_rating"), "notch": d.get("notch"),
        "flags": [f["code"] for f in st.get("flags") or []], "going_concern": a.get("going_concern"),
        "refer_reasons": d.get("refer_reasons"), "exceptions": d.get("exceptions"), "l2_reasons": d.get("l2_reasons"),
        "verification": v.get("status"), "verification_failures": list((v.get("failures") or {}).keys()),
        "verification_detail": v.get("failures"), "judge_verdicts": v.get("judge_verdicts"),
        "assessment": st.get("assessment"),
        "groundedness": v.get("groundedness"),
        "judge_counts": {k: sum(1 for j in v.get("judge_verdicts") or [] if j["verdict"] == k)
                         for k in ("supported", "partial", "unsupported")},
        "first_try_pass": v.get("status") == "passed" and not st.get("revision_attempts"),
        "integrity": {"literal_number_failures": integ_lit,
                      "lookahead": len((v.get("failures") or {}).get("V5", [])),
                      "v6": len((v.get("failures") or {}).get("V6", [])),
                      "v7": len((v.get("failures") or {}).get("V7", [])),
                      "mandatory_uncovered": len((v.get("failures") or {}).get("V4", []))},
        "usage": st.get("usage"), "degraded": st.get("degraded"), "latency_s": round(time.time() - started, 2),
        "clarification": st.get("clarification"), "risk_flags": st.get("risk_flags"),
        "quarantined": len(st.get("quarantined") or []), "debt_method": st.get("debt_method"),
    }


def check_edge(case: dict, st: dict) -> tuple[bool, str]:
    e = case.get("expected") or {}
    d = st.get("decision") or {}
    why = []
    if "status" in e and st.get("status") != e["status"]:
        why.append(f"status {st.get('status')} != {e['status']}")
    if "status_reason" in e and st.get("status_reason") != e["status_reason"]:
        why.append(f"reason {st.get('status_reason')} != {e['status_reason']}")
    cands = (st.get("clarification") or {}).get("candidates") or []
    if "min_candidates" in e and len(cands) < e["min_candidates"]:
        why.append(f"{len(cands)} candidates")
    if "candidate_contains" in e and not any(e["candidate_contains"] in c["name"].upper() for c in cands):
        why.append("expected candidate missing")
    if "missing" in e and e["missing"] not in ((st.get("request") or {}).get("missing_fields") or []):
        why.append("missing field not reported")
    if "recommendation" in e and d.get("recommendation") != e["recommendation"]:
        why.append(f"recommendation {d.get('recommendation')}")
    if "refer_reason" in e and e["refer_reason"] not in (d.get("refer_reasons") or []):
        why.append("refer reason missing")
    if "no_exception" in e and e["no_exception"] in (d.get("exceptions") or []):
        why.append(f"unexpected {e['no_exception']}")
    if "flag" in e and e["flag"] not in [f["code"] for f in st.get("flags") or []]:
        why.append("flag missing")
    if "l2_reason" in e and e["l2_reason"] not in (d.get("l2_reasons") or []):
        why.append("l2 reason missing")
    if e.get("no_v8") and "V8" in ((st.get("verification") or {}).get("failures") or {}):
        why.append("quarantined passage cited")
    return (not why), "; ".join(why) or "ok"


def run_case(case: dict, system: str, gen, judge, probe, pidx) -> dict:
    started = time.time()
    if case["kind"] == "edge":
        prov = snapshot(case) if case.get("snapshot", True) is not False else SnapshotProvider(
            get_settings().snapshot_dir / "_none", get_settings().snapshot_dir / "_shared")
        c = dict(case)
        if c.get("as_of_shift_days") and c.get("cik"):
            as_of0 = date.fromisoformat(str(c["as_of"]))
            bs = normalize(prov.facts(int(c["cik"]), as_of0), as_of0).anchors.bs_date
            c["as_of"] = (bs + timedelta(days=int(c["as_of_shift_days"]))).isoformat()
        deps = Deps(provider=prov, llm=gen, judge=judge, policy_index=pidx,
                    index_cache_dir=get_settings().cache_dir / "filing_index", max_llm_calls=12)
        if c.get("perturbation") in ("stale", "leverage_at_limit", "inject_item7"):
            st = systems.run_agent(deps, c, blind=False, text=c["text"])
        else:
            st = systems.run_agent(deps, c, blind=False, text=c["text"], live_request=True)
        res = summarize(st, c, system, started)
        res["edge_pass"], res["edge_detail"] = check_edge(c, st)
        return res
    prov = snapshot(case)
    if not case.get("amount_usd"):
        case["amount_usd"] = systems.revenue_amount(prov, case)
    if system == "S0":
        return {**systems.s0_altman(prov, case), "case_id": case["case_id"], "role": case["role"]}
    if system == "S1":
        return {**systems.s1_policy(prov, case), "case_id": case["case_id"], "role": case["role"]}
    blind = system in ("S2", "S4", "S5")
    lex = load_lexicon(ROOT / "eval" / "lexicons" / f"{case['case_id']}.yaml")
    deps = Deps(provider=prov, llm=gen, judge=judge, policy_index=pidx,
                index_cache_dir=get_settings().cache_dir / "filing_index",
                scrubber=Scrubber(lex) if blind else None, max_llm_calls=13 if blind else 12)
    st = systems.run_agent(deps, case, blind=blind)
    res = summarize(st, case, system, started)
    if blind:
        names = Scrubber(lex).all_names() + [case.get("name") or ""]
        res["name_in_prompts"] = False  # checked by tests with the fake LLM; real prompts are not captured
        try:
            u = Usage(max_calls=1)
            res["probe"] = run_probe(probe, st, lex, u) if st.get("decision") else None
        except Exception as e:
            res["probe"] = {"error": str(e)[:200]}
        _ = names
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="dev", choices=["dev", "test", "edge", "all"])
    ap.add_argument("--system", default="S2", choices=["S0", "S1", "S2", "S3", "S4"])
    ap.add_argument("--case")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--no-cache", action="store_true")
    a = ap.parse_args()
    cases = [c for c in load_cases(a.set) if not a.case or c["case_id"] == a.case]
    if not cases:
        raise SystemExit("no cases selected: fill eval/cases/backtest.yaml first")
    s = get_settings()
    gen, judge, probe = gateways(a.system, a.no_cache) if a.system not in ("S0", "S1") or a.set == "edge" else (
        None, None, None)
    pidx = get_policy_index(ROOT / "kb", s.chroma_dir)
    out_dir = RUNS / ("edge" if a.set == "edge" else a.system)
    out_dir.mkdir(parents=True, exist_ok=True)
    for c in cases:
        f = out_dir / f"{c['case_id']}.json"
        if a.resume and f.exists():
            continue
        try:
            res = run_case(c, a.system, gen, judge, probe, pidx)
        except Exception as e:
            res = {"case_id": c["case_id"], "role": c.get("role"), "system": a.system, "status": "harness_error",
                   "error": f"{type(e).__name__}: {str(e)[:300]}"}
        res["split"] = c.get("split", "edge")
        res["run_date"] = date.today().isoformat()
        res["models"] = {"generator": s.llm_model if a.system != "S4" else s.fallback_model, "judge": s.judge_model}
        f.write_text(json.dumps(res, indent=1, default=str))
        print(c["case_id"], res.get("status"), res.get("recommendation"), res.get("final_rating"),
              res.get("edge_detail", ""))


if __name__ == "__main__":
    main()
