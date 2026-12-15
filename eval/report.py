"""Aggregate eval/reports/runs/* into eval/reports/{timestamp}.json and latest.md."""

from __future__ import annotations

import json
import statistics
import subprocess
from datetime import UTC, datetime

from app.config import project_root
from eval.metrics import backtest_metrics, flagged

ROOT = project_root()
RUNS = ROOT / "eval" / "reports" / "runs"


def _fmt(t) -> str:
    if t is None or t[0] is None:
        return "n/a"
    return f"{t[0]:.2f} [{t[1]:.2f}, {t[2]:.2f}]"


def load(system_dir) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(system_dir.glob("*.json"))]


def main() -> None:
    report: dict = {"generated_at": datetime.now(UTC).isoformat()}
    try:
        report["git"] = subprocess.run(["git", "describe", "--tags", "--always", "--dirty"], capture_output=True,
                                       text=True, cwd=ROOT).stdout.strip()
    except Exception:
        report["git"] = "unknown"
    L = ["# Evaluation report", "", f"Generated {report['generated_at']} at `{report['git']}`.", "",
         "> Small sample; intervals are wide; results are indicative. Northwind Bank is fictional.", ""]
    systems = {}
    for d in sorted(p for p in RUNS.glob("*") if p.is_dir() and p.name != "edge"):
        allres = [r for r in load(d) if r.get("role")]
        for split in ("test", "dev"):
            res = [r for r in allres if r.get("split") == split]
            if res:
                systems[f"{d.name} ({split})"] = {"metrics": backtest_metrics(res), "cases": res}
    if systems:
        L += ["## Backtest (headline = test split; dev split shown separately, used for tuning)", "",
              "| System | n (dist/healthy) | Recall | Specificity | Balanced accuracy |", "|---|---|---|---|---|"]
        for name, s in systems.items():
            m = s["metrics"]
            ba = "n/a" if m["balanced_accuracy"] is None else f"{m['balanced_accuracy']:.2f}"
            L.append(f"| {name} | {m['n_distressed']}/{m['n_healthy']} | {_fmt(m['recall'])} | "
                     f"{_fmt(m['specificity'])} | {ba} |")
        L.append("")
        for name, s in systems.items():
            L += [f"### Per case: {name}", "",
                  "| Case | Role | Recommendation | Final rating | Flagged | Flags | Notch | Going concern | Leak |",
                  "|---|---|---|---|---|---|---|---|---|"]
            for r in s["cases"]:
                leak = (r.get("probe") or {}).get("leak")
                L.append(f"| {r['case_id']} | {r.get('role')} | {r.get('recommendation')} | {r.get('final_rating')} | "
                         f"{flagged(r)} | {', '.join(r.get('flags') or [])} | {r.get('notch')} | "
                         f"{r.get('going_concern')} | {leak} |")
            L.append("")
            agent = [r for r in s["cases"] if "verification" in r]
            if agent:
                leaks = [r for r in agent if (r.get("probe") or {}).get("leak") is not None]
                lr = sum(1 for r in leaks if r["probe"]["leak"]) / len(leaks) if leaks else None
                nl = [r for r in agent if not (r.get("probe") or {}).get("leak")]
                integ = {k: sum(r["integrity"][k] for r in agent) for k in agent[0]["integrity"]}
                g = [r["groundedness"] for r in agent if r.get("groundedness") is not None]
                jc = {k: sum(r["judge_counts"][k] for r in agent) for k in ("supported", "partial", "unsupported")}
                tot = sum(jc.values()) or 1
                lat = sorted(r["latency_s"] for r in agent)
                calls = [r["usage"]["llm_calls"] for r in agent if r.get("usage")]
                L += [f"**Integrity ({name})**: {integ}; first-try verification pass rate "
                      f"{sum(r['first_try_pass'] for r in agent) / len(agent):.2f}; mean groundedness "
                      f"{statistics.mean(g):.2f}" if g else f"**Integrity ({name})**: {integ}",
                      f"; claims supported {jc['supported'] / tot:.2f} (partial {jc['partial']}, unsupported "
                      f"{jc['unsupported']}).", "",
                      f"**Leakage**: rate {lr if lr is None else round(lr, 2)}; metrics on non-leaked cases: "
                      f"{backtest_metrics(nl) if nl else 'n/a'}", "",
                      f"**Efficiency**: LLM calls/run mean {statistics.mean(calls) if calls else 'n/a'}; latency p50 "
                      f"{lat[len(lat) // 2]}s, p95 {lat[int(len(lat) * 0.95) - 1] if lat else 'n/a'}s", ""]
    edge_dir = RUNS / "edge"
    if edge_dir.exists():
        edge = load(edge_dir)
        ok = sum(1 for r in edge if r.get("edge_pass"))
        L += ["## Edge cases", "", f"Match rate {ok}/{len(edge)}.", "", "| Case | Pass | Detail | Status |",
              "|---|---|---|---|"]
        L += [f"| {r['case_id']} | {r.get('edge_pass')} | {r.get('edge_detail')} | {r.get('status')} |" for r in edge]
        L.append("")
        report["edge"] = edge
    report["systems"] = {k: v["metrics"] for k, v in systems.items()}
    out = ROOT / "eval" / "reports"
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    (out / f"{ts}.json").write_text(json.dumps(report, indent=1, default=str))
    (out / "latest.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
