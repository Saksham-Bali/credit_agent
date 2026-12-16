"""Scripted fake LLM and in-memory data provider for offline tests."""

from __future__ import annotations

import re
from datetime import date

from app.data.fred import RateObs
from app.data.submissions import FilingRef
from app.data.tickers import TickerIndex
from app.graph.nodes.pipeline import InterpretOut, amounts_in_text
from app.llm.guard import Usage
from app.resilience import RunFailure
from app.schemas import Assessment, Finding, MemoDraft
from app.verify.checks import JudgeOut, JudgeVerdict
from tests.factsets import healthy_company

ITEM7 = ("Liquidity and capital resources. Our primary sources of liquidity are cash from operations and our "
         "revolving credit agreement, which contains a maximum leverage covenant. We were in compliance with all "
         "covenants. Debt maturities are staggered and we expect to refinance maturities as they come due. ") * 40
ITEM1A = ("Risk factors. Competition is intense. Supply chain disruption could affect results. Our indebtedness could "
          "limit flexibility. ") * 40
ITEM8 = ("Notes to financial statements. Note 7 Debt. The credit agreement matures in 2028. Commitments and "
         "contingencies include litigation in the ordinary course. ") * 30
ITEM1 = "Business. The company sells consumer products through stores and online. " * 30


class FakeProvider:
    def __init__(self, facts=None, sic=5331, name="TARGET CORP", ticker="TGT", cik=27419, sections=None,
                 has_tenk=True, usgaap=True, extra_companies=()):
        self.degraded: list[str] = []
        self._facts = facts if facts is not None else healthy_company(scale=1e6)
        self.cik, self.name, self.ticker, self.sic = cik, name, ticker, sic
        self._sections = sections or {"1": ITEM1, "1A": ITEM1A, "7": ITEM7, "8": ITEM8, "_extraction": "edgartools"}
        self.has_tenk, self.usgaap = has_tenk, usgaap
        rows = {"0": {"cik_str": cik, "ticker": ticker, "title": name}}
        for i, (c, t, n) in enumerate(extra_companies, start=1):
            rows[str(i)] = {"cik_str": c, "ticker": t, "title": n}
        self._tickers = TickerIndex(rows)
        self.base_rate_fail = False

    def resolve(self, query, ticker):
        return self._tickers.resolve(query, ticker)

    def submissions(self, cik):
        filings = []
        if self.has_tenk:
            filings.append(FilingRef("0000027419-24-000010", "10-K", date(2024, 2, 20), date(2023, 12, 31), "",
                                     "tgt-10k.htm"))
            filings.append(FilingRef("0000027419-24-000050", "10-Q", date(2024, 10, 30), date(2024, 9, 30), "",
                                     "tgt-10q.htm"))
        else:
            filings.append(FilingRef("0000000000-24-000001", "20-F", date(2024, 6, 1), None, "", "x.htm"))
        return {"entity": {"cik": cik, "name": self.name, "former_names": [], "tickers": [self.ticker],
                           "sic": self.sic, "sic_description": "Retail-Variety Stores"}, "filings": filings}

    def has_usgaap(self, cik):
        return self.usgaap

    def facts(self, cik, as_of):
        return [f for f in self._facts if f.filed <= as_of]

    def filings(self, cik, as_of, forms):
        return sorted([f for f in self.submissions(cik)["filings"] if f.form in forms and f.filing_date <= as_of],
                      key=lambda f: f.filing_date, reverse=True)

    def sections(self, cik, accession, form):
        if form.startswith("10-Q"):
            return {"10Q_MDA": ITEM7[:3000], "_extraction": "edgartools"}
        return self._sections

    def base_rate(self, as_of):
        return RateObs("SOFR", date(2024, 11, 29), 0.0458, "https://fred.stlouisfed.org/series/SOFR")


_IDS = re.compile(r"\[([FPQRT]\d+)\]")


class FakeLLM:
    """Scripted per-node responses. Override any node with a callable(messages) -> object."""

    def __init__(self, overrides=None, fail_tools=False):
        self.calls: list[str] = []
        self.prompts: list[str] = []
        self.overrides = overrides or {}
        self.fail_tools = fail_tools
        self.counts: dict[str, int] = {}

    def _count(self, usage: Usage, node: str):
        if usage.llm_calls >= usage.max_calls:
            raise RunFailure("llm_budget_exceeded")
        usage.llm_calls += 1
        self.calls.append(node)
        self.counts[node] = self.counts.get(node, 0) + 1

    def structured(self, schema, messages, usage, node=""):
        self._count(usage, node)
        text = "\n".join(m["content"] for m in messages if isinstance(m.get("content"), str))
        self.prompts.append(text)
        if node in self.overrides:
            out = self.overrides[node](messages, self.counts[node])
            if out is not None:
                return out
        if schema is InterpretOut:
            return self._interpret(messages[-1]["content"])
        if schema is Assessment:
            return self._assess(text)
        if schema is MemoDraft:
            return self._draft(text)
        if schema is JudgeOut:
            ids = re.findall(r"claim_id: (\S+)", text)
            return JudgeOut(verdicts=[JudgeVerdict(claim_id=i, verdict="supported", reason="ok") for i in ids])
        raise AssertionError(f"unexpected schema {schema}")

    def tool_round(self, messages, tools, usage):
        self._count(usage, "investigate")
        self.prompts.append("\n".join(m["content"] for m in messages if isinstance(m.get("content"), str)))
        if "investigate" in self.overrides:
            return self.overrides["investigate"](messages, self.counts["investigate"])
        if self.fail_tools:
            raise RunFailure("malformed_tool_calls")
        if not any(m["role"] == "tool" for m in messages):
            return {"content": "", "tool_calls": [
                {"name": "search_filing", "args": {"query": "liquidity and capital resources", "item": "7"}, "id": "c1"},
                {"name": "search_policy", "args": {"query": "current ratio exception"}, "id": "c2"},
                {"name": "get_debt_maturities", "args": {}, "id": "c3"}]}
        return {"content": "done", "tool_calls": []}

    @staticmethod
    def _interpret(text):
        if "poem" in text.lower():
            return InterpretOut(is_credit_request=False)
        m = re.search(r"([A-Z][A-Za-z&\.\- ]+?) has asked", text) or \
            re.search(r"for ([A-Z][A-Za-z&\.\- ]+?)(?:[\.,<?(]|$| has| to)", text)
        borrower = m.group(1).strip() if m else None
        amts = amounts_in_text(text)
        tenor = 2 if "two-year" in text else (3 if "three-year" in text or "3-year" in text else None)
        return InterpretOut(is_credit_request=True, borrower_query=borrower, amount_usd=amts[0] if amts else None,
                            tenor_years=tenor, facility_type="revolving_credit_facility" if "revolv" in text.lower()
                            else None)

    @staticmethod
    def _assess(text):
        ids = _IDS.findall(text)
        p = next((i for i in ids if i.startswith("P")), None)
        q = next((i for i in ids if i.startswith("Q")), None)
        any_id = p or q or "R1"
        mand = re.findall(r"\[MANDATORY\] (\w+)", text)
        findings = [Finding(flag_code=c, summary="The filings address this flag [" + (p or any_id) + "].",
                            direction="negative", evidence_ids=[p or any_id]) for c in mand]
        findings.append(Finding(flag_code=None, summary="Liquidity is supported by the revolving credit agreement.",
                                direction="positive", evidence_ids=[p or any_id]))
        gc = "hypothetical_mention" if "GC_KEYWORD" in text and p else "not_applicable"
        return Assessment(findings=findings, going_concern=gc, going_concern_evidence_ids=[p] if gc != "not_applicable"
                          else [], notch=0, notch_reason_code="none", caution="none",
                          risks=[Finding(summary="Leverage could rise in a downturn.", direction="negative",
                                         evidence_ids=[p or any_id])],
                          mitigants=[Finding(summary="Policy allows exceptions with conditions.", direction="positive",
                                             evidence_ids=[q or any_id])])

    @staticmethod
    def _draft(text):
        ids = _IDS.findall(text)
        c = ids[0] if ids else "R1"
        return MemoDraft(
            executive_summary="Company requests {{m:facility_amount}} for {{m:tenor_years}} [" + c + "].",
            business_overview="The borrower operates retail stores [" + c + "].",
            financial_analysis="Pro forma leverage is {{m:leverage_pf}} and coverage is {{m:coverage_pf}}.",
            risks_and_mitigants="Risks are described in Item 1A of the 10-K [" + c + "].",
            structure_rationale="Covenants follow policy, with maximum leverage {{m:covenant_max_leverage}}.",
            recommendation_rationale="The final rating is {{m:final_rating}}.")
