from datetime import date

import pytest

from app.knowledge.scrub import Scrubber
from eval.metrics import backtest_metrics, flagged, wilson
from eval.run import check_edge
from eval.systems import run_agent
from scripts.suggest_peers import survival_windows
from tests.fakes import ITEM1, ITEM1A, ITEM7, ITEM8, FakeLLM, FakeProvider
from tests.graph_helpers import policy_index


def test_wilson():
    p, lo, hi = wilson(4, 5)
    assert p == 0.8 and lo == pytest.approx(0.3755, abs=1e-3) and hi == pytest.approx(0.9638, abs=1e-3)
    assert wilson(0, 0) == (None, None, None)


def test_flagged_and_metrics():
    assert flagged({"recommendation": "refer"}) and flagged({"recommendation": "approve", "final_rating": 8})
    assert not flagged({"recommendation": "approve_with_conditions", "final_rating": 7})
    m = backtest_metrics([{"role": "distressed", "recommendation": "decline"},
                          {"role": "healthy", "recommendation": "approve", "final_rating": 3}])
    assert m["tp"] == 1 and m["tn"] == 1 and m["balanced_accuracy"] == 1.0


def test_peer_windows_capped_at_today():
    bk, alive = survival_windows(date(2025, 6, 1), today=date(2026, 12, 15))
    assert bk == date(2026, 12, 15) and alive == date(2026, 12, 15)
    bk, alive = survival_windows(date(2020, 1, 1), today=date(2026, 12, 15))
    assert bk < date(2023, 1, 15) and alive < bk


def test_blind_run_never_sends_name(tmp_path):
    name = "TARGET CORP"
    secs = {"1": "Target Corporation operates Target stores and the Good & Gather brand. " + ITEM1,
            "1A": ITEM1A, "7": "Target Corporation liquidity. " + ITEM7, "8": ITEM8, "_extraction": "edgartools"}
    llm = FakeLLM()
    from app.graph.state import Deps

    deps = Deps(provider=FakeProvider(sections=secs), llm=llm, judge=llm, policy_index=policy_index(),
                index_cache_dir=tmp_path,
                scrubber=Scrubber({"names": [name, "Target Corporation", "Target"], "tickers": ["TGT"],
                                   "brands": ["Good & Gather"]}))
    case = {"case_id": "T1", "cik": 27419, "as_of": "2024-12-01", "amount_usd": 50e6, "name": name, "ticker": "TGT"}
    st = run_agent(deps, case, blind=True)
    assert st["status"] in ("approved", "referred", "declined"), st.get("status_reason")
    joined = "\n".join(llm.prompts)
    assert "Target" not in joined and "TARGET" not in joined and "TGT" not in joined.split()
    assert "27419" not in joined and "Good & Gather" not in joined
    assert st["borrower"]["alias"] == "Company A"


def test_check_edge():
    ok, _ = check_edge({"expected": {"status": "out_of_scope", "status_reason": "excluded_sector"}},
                       {"status": "out_of_scope", "status_reason": "excluded_sector"})
    assert ok
    bad, why = check_edge({"expected": {"flag": "INJECTION_IN_TEXT"}}, {"flags": []})
    assert not bad and "flag" in why
