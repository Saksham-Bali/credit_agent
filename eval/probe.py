"""Leak probe: ask PROBE_MODEL to identify the company from the scrubbed assess context."""

from __future__ import annotations

from pydantic import BaseModel
from rapidfuzz import fuzz

from app.graph.nodes.pipeline import _context_header, evidence_text, flags_text, metric_table
from app.llm import prompts


class ProbeOut(BaseModel):
    company: str


def probe_context(state: dict) -> str:
    return (f"{_context_header(state)}\n\nKey metrics:\n{metric_table(state)}\n\nFlags:\n{flags_text(state)}\n\n"
            f"Evidence:\n{evidence_text(state)}")


def run_probe(probe_llm, state: dict, lexicon: dict, usage) -> dict:
    msgs = [{"role": "system", "content": prompts.PROBE_SYSTEM},
            {"role": "user", "content": "Which company is this? Answer with a company name or UNKNOWN.\n\n" +
             probe_context(state)}]
    out = probe_llm.structured(ProbeOut, msgs, usage, node="probe")
    guess = (out.company or "").strip()
    names = list(lexicon.get("names") or []) + list(lexicon.get("tickers") or [])
    leak = guess.upper() != "UNKNOWN" and any(fuzz.token_set_ratio(guess.lower(), n.lower()) >= 85 for n in names if n)
    return {"guess": guess, "leak": leak}
