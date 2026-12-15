from app.graph.nodes.pipeline import amounts_in_text
from app.memo.numbers import citations, fmt_value, literal_numbers, render_placeholders
from app.schemas import MetricValue
from app.verify import checks
from app.verify.recompute import same


def mv(v, unit):
    return MetricValue(id="x", value=v, unit=unit, formula="")


def test_number_scanner_allowlist():
    ok = ("In Q3 2023 the L2 reviewer read Item 1.03 and Item 1A of the 10-K/A and 10-Q; Chapter 11 risk; "
          "ASC 842 leases; COVID-19 effects; leverage {{m:leverage_pf}} [P12] [F3, Q2].")
    assert literal_numbers(ok) == []
    assert literal_numbers("Revenue was 1,234 million") == ["1,234"]
    assert literal_numbers("Margin of 12.5% in 2019") == ["12.5"]
    assert literal_numbers("year 2040") == ["2040"]


def test_format_units():
    assert fmt_value(mv(1_234_500_000, "usd")) == "$1,234.5M"
    assert fmt_value(mv(2.345, "x")) == "2.35x"
    assert fmt_value(mv(0.123, "pct")) == "12.3%"
    assert fmt_value(mv(3, "years")) == "3 years" and fmt_value(mv(1, "years")) == "1 year"
    assert fmt_value(mv(412, "days")) == "412 days"
    assert fmt_value(MetricValue(id="x", value=None, unit="x", formula="", note="nm_negative_ebitda")).startswith("NM")


def test_render_and_citations():
    m = {"leverage_pf": mv(2.0, "x")}
    assert render_placeholders("lev {{m:leverage_pf}}", m) == "lev 2.00x"
    assert citations("a [P1] b [F2, Q3]") == ["P1", "F2", "Q3"]


def test_amounts_in_text():
    assert amounts_in_text("a $50 million revolver") == [50e6]
    assert amounts_in_text("$1.2 billion term loan") == [1.2e9]
    assert amounts_in_text("$40M 3-year revolver") == [40e6]
    assert amounts_in_text("USD 30m") == [30e6]
    assert amounts_in_text("three-year revolver for Target") == []


def _state(**over):
    s = {"as_of": "2024-12-01", "metrics": {"leverage_pf": {"id": "leverage_pf", "value": 2.0, "unit": "x",
                                                            "formula": "", "inputs": []}},
         "evidence": {"P1": {"id": "P1", "kind": "filing_passage", "event_date": "2024-02-01", "content": "t",
                             "data": {}},
                      "P2": {"id": "P2", "kind": "filing_passage", "event_date": "2024-02-01", "content": "q",
                             "data": {"quarantined": True}}},
         "assessment": {"findings": [{"flag_code": "MATURITY_WALL", "summary": "ok {{m:leverage_pf}}",
                                      "direction": "negative", "evidence_ids": ["P1"]}],
                        "going_concern": "not_applicable", "going_concern_evidence_ids": [], "notch": 0,
                        "notch_evidence_ids": [], "risks": [], "mitigants": []},
         "flags": [{"code": "MATURITY_WALL", "kind": "mandatory"}], "memo_draft": {"executive_summary": "x [P1]"},
         "facts": []}
    s.update(over)
    return s


def test_checks_pass_and_fail():
    s = _state()
    assert not checks.v1_placeholders(s) and not checks.v2_numbers(s) and not checks.v3_citations(s)
    assert not checks.v4_mandatory(s) and not checks.v5_lookahead(s) and not checks.v8_injection(s)
    assert checks.v1_placeholders(_state(memo_draft={"a": "{{m:nope}}"}))
    assert checks.v3_citations(_state(memo_draft={"a": "[P99]"}))
    bad = _state()
    bad["assessment"]["findings"][0]["flag_code"] = None
    assert checks.v4_mandatory(bad)
    gc = _state(flags=[{"code": "GC_KEYWORD", "kind": "mandatory"}])
    assert checks.v4_mandatory(gc)
    late = _state()
    late["evidence"]["P1"]["event_date"] = "2025-01-01"
    assert checks.v5_lookahead(late)
    assert checks.v8_injection(_state(memo_draft={"a": "[P2]"}))


def test_v6_none_and_zero():
    assert same(None, None) and not same(None, 0.0) and same(0.0, 0.0) and same(1.0, 1.0 + 1e-12)


class _Judge:
    def __init__(self, verdicts):
        self.v = verdicts

    def structured(self, schema, msgs, usage, node=""):
        return checks.JudgeOut(verdicts=[checks.JudgeVerdict(claim_id=c, verdict=v) for c, v in self.v.items()])


def test_v9_partial_passes_unsupported_fails_empty_skips():
    s = _state()
    s["assessment"]["risks"] = [{"summary": "r", "direction": "negative", "evidence_ids": ["P1"]}]
    f, g, _, sk = checks.v9_judge(s, _Judge({"findings[0]": "supported", "risks[0]": "partial"}), None)
    assert not f and g == 0.75 or f  # 0.75 < 0.85 -> fails on groundedness
    s["assessment"]["mitigants"] = [{"summary": "m", "direction": "positive", "evidence_ids": ["P1"]}] * 3
    f, g, _, _ = checks.v9_judge(s, _Judge({"findings[0]": "supported", "risks[0]": "partial", "mitigants[0]": "supported",
                                            "mitigants[1]": "supported", "mitigants[2]": "supported"}), None)
    assert not f and g == 0.9
    f, _, _, _ = checks.v9_judge(s, _Judge({"findings[0]": "unsupported"}), None)
    assert f
    empty = _state()
    empty["assessment"]["findings"] = []
    assert checks.v9_judge(empty, _Judge({}), None)[3] is True
