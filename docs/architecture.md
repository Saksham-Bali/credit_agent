# Architecture

## Components

```mermaid
flowchart LR
    RM[Relationship manager] --> UI[Streamlit reviewer website :8501]
    REV[Credit officers L1 / L2] --> UI
    UI -->|REST + X-API-Key| API[FastAPI :8000, one worker]
    API --> RUN[Runner: background start, synchronous resume, per-run lock]
    RUN --> G[LangGraph workflow]
    G --> GW[LLM gateway: limiter, cache, budget, fallback]
    GW --> GEM[Gemini 2.5 Flash - generator]
    GW --> GROQ[Groq gpt-oss-120b - judge, probe, fallback]
    G --> DP[DataProvider]
    DP -->|live| SEC[SEC EDGAR: tickers, submissions, XBRL facts, filing text]
    DP -->|live| FRED[FRED: SOFR / DGS3MO]
    DP -->|evaluation| SNAP[(Frozen snapshots in data/snapshots)]
    G --> PIDX[(Policy KB: Chroma + bge-small)]
    G --> FIDX[(Filing passages: BM25 per accession)]
    G --> CP[(SQLite checkpoints)]
    API --> DB[(SQLite app.db: runs, audit log)]
    G -->|book node only, after final approval| LOS[Mock loan system :8001]
```

| Layer | Package | Responsibility |
|---|---|---|
| Data | `app/data/` | SEC client (user agent, 8 req/s, retries, disk cache with stale fallback), FRED client, `LiveProvider` / `SnapshotProvider` / `FaultyProvider` |
| Finance | `app/finance/` | Point-in-time fact selection, period anchors, TTM, per-period tag resolution, six debt paths, metrics, Altman Z'' |
| Policy | `app/policy/` | `policy.yaml` (single source of truth), scorecard, recommendation logic, pricing, covenants, approval routing, rendered policy documents |
| Knowledge | `app/knowledge/` | Policy retrieval, filing cleaning/chunking/BM25, going-concern scan, injection detector, blind-mode scrubber |
| Workflow | `app/graph/` | State, nodes, investigation tools, review validation, graph wiring |
| LLM | `app/llm/` | Gateway (rate limiter, provider fallback, response cache, call budget, structured output with one repair), prompts |
| Verification | `app/verify/` | Checks V1-V9, independent recomputation |
| Memo | `app/memo/` | Placeholder rendering, number scanner, memo renderer |
| Service | `app/main.py`, `app/runner.py`, `app/store.py`, `los/`, `ui/` | API, run persistence and audit, mock loan system, reviewer website |
| Evaluation | `eval/`, `scripts/` | Case research, snapshots, harness (S0-S4), leak probe, report, gold check |

## Workflow

```mermaid
flowchart TD
    A[intake] --> B[interpret]
    B -->|clarify / out of scope| Z[finalize]
    B --> C[resolve_entity]
    C -->|ambiguous / excluded / not a 10-K filer| Z
    C --> D[fetch_data]
    D --> E[compute]
    E -->|first pass| F[investigate: LLM tool loop, max 4 rounds]
    E -->|after an L1 edit| H
    F --> G[assess]
    G --> H[decide]
    H -->|first pass, or recommendation changed| I[draft_memo]
    H -->|after an edit, unchanged| V
    I --> V[verify]
    V -->|one revision: citations / flags / judge| G
    V -->|one revision: placeholders / numbers| I
    V --> R[route]
    R --> L1[review_l1: interrupt]
    L1 -->|edit| E
    L1 -->|approve, L2 needed| L2[review_l2: interrupt]
    L2 -->|send back| L1
    L1 -->|final| K{approved?}
    L2 --> K
    K -->|yes| BK[book]
    K -->|no| Z
    BK --> Z
```

Which steps use an LLM: `interpret` (structured), `investigate` (tool calls), `assess` (structured), `draft_memo`
(structured), and the judge inside `verify`. Everything else, including every number, is code.

## Request lifecycle

1. `POST /v1/credit-requests` stores a run (`running`) and starts the graph in a background thread.
2. The graph runs to `review_l1`, where `interrupt()` pauses it; the checkpoint is written to SQLite and the run
   becomes `awaiting_l1` with a review payload (memo, decision, checks, flags, verification).
3. `POST .../reviews` validates the decision (level, four-eyes, override note, edit bounds), takes the per-run lock
   (409 on a concurrent review), and resumes the graph with `Command(resume=...)` synchronously.
4. A final approval reaches `book`, which calls the loan system with `Idempotency-Key: run_id`; then `finalize`.
5. Every status change and review is written to the append-only `audit_log`.

Because checkpoints are on disk, a run awaiting review survives an API restart; runs left `running` are marked
`failed` (`interrupted_by_restart`) at start-up.

## Data and point-in-time

Every fact carries its `filed` date and only facts filed on or before the as-of date are used. Evaluation uses frozen
snapshots (`data/snapshots/`) built from the same SEC/FRED clients, so results are reproducible without network
access. Check V5 fails any run that cites evidence dated after the as-of date.
