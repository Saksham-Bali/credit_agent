"""Gold financials accuracy: python -m eval.gold_check
eval/gold/{case_id}.json: {"case_id", "cik", "as_of", "values": {field: {"value": float, "source": "url + page"}}}"""

from __future__ import annotations

import json
from datetime import date

from app.config import get_settings, project_root
from app.data.provider import SnapshotProvider
from app.finance.metrics import compute_base_metrics
from app.finance.normalize import normalize

FIELDS = {"revenue": "revenue_ttm", "operating_income": "operating_income_ttm", "d_and_a": "d_and_a_ttm",
          "interest_expense": "interest_expense_ttm", "total_debt": "total_debt", "cash": "cash",
          "current_assets": "current_assets", "current_liabilities": "current_liabilities",
          "total_assets": "total_assets", "cfo": "cfo_ttm"}


def main() -> None:
    s = get_settings()
    rows, hit, n = [], 0, 0
    methods = {}
    for p in sorted((project_root() / "eval" / "gold").glob("*.json")):
        g = json.loads(p.read_text())
        as_of = date.fromisoformat(g["as_of"])
        prov = SnapshotProvider(s.snapshot_dir / g["case_id"], s.snapshot_dir / "_shared")
        norm = normalize(prov.facts(int(g["cik"]), as_of), as_of)
        m = compute_base_metrics(norm, 10e6, 3, None, 0.02, as_of)
        methods[norm.debt_method] = methods.get(norm.debt_method, 0) + 1
        for f, mid in FIELDS.items():
            gv = (g["values"].get(f) or {}).get("value")
            if gv is None:
                continue
            ours = m[mid].value
            ok = ours is not None and abs(ours - gv) <= 0.005 * max(abs(gv), 1)
            hit += ok
            n += 1
            rows.append(f"| {g['case_id']} | {f} | {gv:,.0f} | {'' if ours is None else f'{ours:,.0f}'} | {ok} |")
    print(f"Field accuracy: {hit}/{n} = {hit / n:.2%}" if n else "no gold files yet")
    print(f"Debt methods: {methods}")
    print("| Case | Field | Gold | Ours | Match |\n|---|---|---|---|---|\n" + "\n".join(rows))


if __name__ == "__main__":
    main()
