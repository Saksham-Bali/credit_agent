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

## Quick start (one command)

Prerequisites: Docker Desktop running, and a `.env` with your keys (copy `.env.example`; see the comments in it).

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

Results: see `eval/reports/latest.md` (filled from a frozen run; not yet run).

## Research scripts

| Script | Purpose |
|---|---|
| `python -m scripts.peek TGT 2024-06-30` | Facts count, latest 10-K, Item 7 length, base rate |
| `python -m scripts.metrics TGT 2024-06-30` | Full metric table and scorecard |
| `python -m scripts.find_bankruptcy --ticker X` | 8-K Item 1.03 date and proposed as-of date |
| `python -m scripts.suggest_peers --cik N --as-of D --candidates A,B,C` | Healthy peer filter |
| `python -m scripts.init_lexicon CASE_ID` | Draft blind-mode scrub list |
| `python -m scripts.build_snapshots` | Freeze evaluation snapshots |
| `python -m scripts.warm_cache TGT JNJ` | Pre-index demo companies |

## Known limitations

- XBRL tagging varies; unusual filers may hit `MISSING_DATA` and be referred rather than guessed.
- Free-tier models; small backtest; intervals are wide.
- SQLite and in-process locks: one API worker only. Production would use Postgres, a job queue, SSO and a model gateway.

See `docs/decisions_log.md` for design decisions.
