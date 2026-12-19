# Northwind credit desk: a governed credit underwriting agent

An agentic workflow that turns a relationship manager's plain-English request ("$50M three-year revolver for
Target") into a policy-checked credit decision and memo, using point-in-time SEC EDGAR and FRED data. Code computes
every number, the LLM investigates and writes with numbers by reference, and two levels of human approval gate a
mock booking.

> Educational analysis of public data; not credit advice; Northwind Bank is fictional.

## How it meets the brief

| # | Brief | What delivers it | Where |
|---|---|---|---|
| 1 | Interprets a business request | Free text → validated `CreditRequest`; ambiguous borrowers and missing amounts trigger clarifying questions; amounts cross-checked against the text | `interpret`, `resolve_entity` |
| 2 | Reasons across multiple steps | LangGraph state machine: anomaly-driven tool loop chosen by the LLM, bounded judgement (±1 notch), verify→revise loop | `app/graph/` |
| 3 | Retrieves enterprise knowledge | Policy KB (Chroma + bge-small, rendered from `policy.yaml`), precedents, BM25 over the borrower's 10-K/10-Q | `app/knowledge/` |
| 4 | Invokes external tools/APIs | SEC EDGAR (submissions, XBRL company facts, filing text), FRED (SOFR), mock loan origination system | `app/data/`, `los/` |
| 5 | Structured response | `CreditDecision` JSON + rendered memo where every number links to its source | `app/schemas.py`, `app/memo/` |
| 6 | Human-in-the-loop approval | L1/L2 with four-eyes, overrides with notes, bounded edits, send-back; survives restarts; audit log | `review_l1/l2`, API, UI |
| 7 | Hallucination checks | Placeholders only (no literal numbers), provenance, look-ahead check, citation and mandatory-flag checks, recomputation, policy consistency, LLM judge | `app/verify/` |
| 8 | Evaluation metrics | Point-in-time backtest on real bankruptcies vs healthy peers, blind mode + leak probe, baselines S0/S1, Wilson intervals, gold financials, edge cases | `eval/` |
| 9 | Failure handling | Retries, 429 fallback chain, cache, call budget, stale-cache fallbacks, deterministic investigation fallback, idempotent booking, per-run lock | `app/llm/guard.py`, `tests/failures/` |
| 10 | Production-ready service | FastAPI (auth, rate limit, body limit, request ids), `/healthz` `/readyz` `/metrics`, structured logs, Docker Compose, CI, live smoke test | `app/main.py`, `docker-compose.yml` |

## Architecture

```mermaid
flowchart LR
    UI[Streamlit UI] -->|REST| API[FastAPI]
    API --> G[LangGraph workflow]
    G --> LLM[Gemini / Groq]
    G --> DP[DataProvider]
    DP -->|live| SEC[SEC EDGAR]
    DP -->|live| FRED[FRED]
    DP -->|backtest| SNAP[(Snapshots)]
    G --> KB[(Policy: Chroma / Filings: BM25)]
    G --> CP[(SQLite checkpoints)]
    G -->|after final approval only| LOS[Mock loan system]
```

Graph: intake → interpret → resolve_entity → fetch_data → compute → investigate (tool loop) → assess → decide →
draft_memo → verify (≤1 revision) → route → review_l1 ⇄ review_l2 → book → finalize. An L1 edit re-runs compute and
decide in code only and redrafts the memo only if the recommendation changes.

## Screens

| Request detail with verified memo | Investigation trace | Audit log |
|---|---|---|
| ![request detail](docs/img/02_request_detail.jpg) | ![trace](docs/img/04_investigation_trace.jpg) | ![audit](docs/img/05_audit_log.jpg) |

Slides: `docs/slides/credit_agent.pptx`.

## Quick start: offline demo (no keys, no internet)

```powershell
.\start.ps1 -Offline
```

Starts everything in Docker and opens **http://localhost:8501** with nothing to configure or type. The website offers
five prepared requests (Target, Rite Aid and Big Lots a year before their bankruptcies, JPMorgan out of scope, and a
filing with an injected instruction). They run the real workflow on frozen SEC/FRED snapshots, replaying model
responses recorded once with `python -m scripts.record_demo`. Reviews, approvals and booking work as normal. Free-text
requests need live mode.

## Quick start: live mode (one command)

Prerequisites: Docker Desktop running, and a `.env` file: copy `.env.example` and fill the five values marked
REQUIRED (free Gemini, Groq and FRED keys, an SEC contact line, and any API key string).

```powershell
.\start.ps1
```

This builds one image, starts the mock loan system (:8001), the API (:8000, one worker) and the reviewer website, waits
until they are healthy and opens **http://localhost:8501**. Stop with `.\start.ps1 -Stop`. Equivalent:
`docker compose up -d --build`.

Without Docker (Miniconda env `credit-agent`):

```powershell
conda create -n credit-agent python=3.11 -y; conda activate credit-agent; pip install -r requirements.lock
```

```powershell
.\start.ps1 -Local
```

Useful URLs: API docs http://localhost:8000/docs, readiness http://localhost:8000/readyz, metrics
http://localhost:8000/metrics.

## Testing: three layers

| Layer | LLM | Command | Shows |
|---|---|---|---|
| Automated tests (CI) | Scripted fake, no network | `python -m pytest` | Code around the model is correct (finance, policy, retrieval, 15+ workflow paths, API, restart/resume, failures) |
| Live smoke test | Real | `python -m pytest -m live tests/live` (stack running) | Deployed service works end to end on live data |
| Evaluation | Real (none for S0/S1) | `python -m eval.run --set test --system S2` then `python -m eval.report` | Decision quality vs real outcomes |

## Evaluation

Point-in-time backtest on real bankruptcies: each distressed company (later filed an 8-K Item 1.03) is assessed 365
days before the event using only data filed by then, against a healthy same-industry peer of similar size. Blind
mode hides the name, ticker and CIK from the model; a probe model then tries to identify the company. Test cases were
run once, after the freeze tag `eval-freeze-1`.

| System (test split, 5 distressed / 5 healthy) | Recall | Specificity |
|---|---|---|
| S0: Altman Z'' alone | 0.80 [0.38, 0.96] | 0.60 [0.23, 0.88] |
| S1: policy engine alone (no LLM) | 1.00 [0.57, 1.00] | 1.00 [0.57, 1.00] |
| **S2: full agent, blind** | **1.00 [0.57, 1.00]** | **1.00 [0.57, 1.00]** |
| S3: full agent, company named | 1.00 [0.57, 1.00] | 1.00 [0.57, 1.00] |

95% Wilson intervals. Test bankruptcies: Big Lots (2024), Wolfspeed (2025), QVC Group, Sleep Number and Children's
Place (2026); peers Ollie's, Diodes, Chewy, La-Z-Boy, Buckle.

| Integrity and quality (S2, test) | Result |
|---|---|
| Literal numbers written by the model, look-ahead violations, recomputation (V6) and policy (V7) mismatches | 0 |
| Mandatory flags without evidence | 0 |
| Mean groundedness (judge) / claims fully supported | 0.95 / 0.87 |
| First-try verification pass rate (rest fixed by one revision) | 0.50 |
| Edge cases (clarification, out of scope, stale data, boundary, injection) | 8 / 8 |
| LLM calls per run / latency p50 | 6.6 / 56 s |
| Leak probe named the company | 5 of 10 |

- **Memory is not driving decisions:** naming the company (S3) changed no decision; outcomes follow the
  code-computed figures.
- **Read with care:** the sample is small, the policy engine alone also scores perfectly here, and the probe
  identified half of the blind companies. On this set the agent's contribution is the cited investigation and the
  verified memo, not higher accuracy than the rules.
- **Gold financials:** 37 of 39 figures for 4 companies match the filed 10-K/10-Q statements within 0.5%
  (`python -m eval.gold_check`). The 2 misses are interest expense for filers without an interest-expense tag, where
  the pipeline falls back to cash interest paid.

Full report: `eval/reports/latest.md`. Failures and fixes: `docs/failure_analysis.md`. Live smoke test:
`eval/reports/smoke_latest.md`.

## Research scripts

| Script | Purpose |
|---|---|
| `python -m scripts.peek TGT 2024-06-30` | Facts count, latest 10-K, Item 7 length, base rate |
| `python -m scripts.metrics TGT 2024-06-30` | Full metric table and scorecard |
| `python -m scripts.find_candidates --start 2020-01-01` | Search EDGAR for 8-K Item 1.03 filings and verify each candidate |
| `python -m scripts.find_bankruptcy --ticker X` | 8-K Item 1.03 date and proposed as-of date for one company |
| `python -m scripts.suggest_peers --cik N --as-of D --candidates A,B,C` | Healthy peer filter |
| `python -m scripts.init_lexicon CASE_ID` | Draft blind-mode scrub list |
| `python -m scripts.build_snapshots` | Freeze evaluation snapshots |
| `python -m scripts.gold_sheet D01 H01` | Prepare gold-financials check sheets |
| `python -m scripts.warm_cache TGT JNJ` | Pre-index demo companies |

## Known limitations

- XBRL tagging varies; unusual filers may hit `MISSING_DATA` and be referred rather than guessed.
- Free-tier models; small backtest; intervals are wide.
- SQLite and in-process locks: one API worker only. Production would use Postgres, a job queue, SSO and a model gateway.

Docs: `docs/architecture.md`, `docs/design_decisions.md`, `docs/domain_primer.md`, `docs/failure_analysis.md`,
`docs/demo_script.md`, `docs/decisions_log.md`.
