# Decisions log

Non-obvious choices made while building.

| # | Date | Decision | Why |
|---|---|---|---|
| D-001 | 2026-12-15 | Python environment is a Miniconda env (`credit-agent`, Python 3.11) instead of `uv`; exact pins are in `requirements.lock` (from `pip freeze`, Windows-only packages removed). `pyproject.toml` lists unpinned top-level deps | The developer's machine standardises on Miniconda |
| D-002 | 2026-12-15 | The graph runs synchronously (`graph.invoke` in `asyncio.to_thread`) with the sync `SqliteSaver`; per-run dependencies (provider, LLM gateways, booking client) are passed in `config["configurable"]["deps"]`, not stored in state | Simpler than the async saver; dependencies are rebuilt after a restart, so a resumed run gets fresh clients. A fresh `LiveProvider` per run keeps the `degraded` list per run |
| D-003 | 2026-12-15 | The FY anchor uses fiscal-year periods from 10-K facts only; `FY_prior` uses any form. A YTD period without a matching prior-year YTD is dropped (TTM falls back to FY) | Avoids odd 12-month figures from 8-Ks becoming the anchor |
| D-004 | 2026-12-15 | If a company has no debt or lease tags at all, `total_debt = 0` with note `no_debt_reported` (not missing) | Otherwise debt-free companies would always be referred for missing data |
| D-005 | 2026-12-15 | Tag resolution tolerates ±3 days on period start/end | Tags in the same filing occasionally disagree by a day |
| D-006 | 2026-12-15 | `interpret` cross-checks the LLM's amount against amounts parsed from the text by regex; a mismatch with a single parsed amount uses the parsed amount, otherwise the amount is treated as missing | "Never invent an amount" enforced in code, not only in the prompt |
| D-007 | 2026-12-15 | V6 rebuilds leaf values from fact ids where the shape is simple (single fact, FY+YTD−prior YTD, debt sum) and otherwise uses the stored leaf; the eight derived formulas are fully re-implemented | Composite leaves (D&A from two tags, derived liabilities) would need the normaliser's logic again |
| D-008 | 2026-12-15 | `route` always re-runs the pure policy engine before review, so a final verification failure adds `VERIFICATION_FAILED` (refer + L2) exactly once | One place to apply late refer reasons |
| D-009 | 2026-12-15 | Node modules are grouped in `app/graph/nodes/pipeline.py` rather than one file per node | Faster to build under the deadline; each node is still a separate function with its own trace event |
| D-010 | 2026-12-15 | The policy index uses Chroma + fastembed when available and falls back to BM25 (also used by tests, which must run offline) | Tests cannot download the embedding model |
| D-011 | 2026-12-15 | The going-concern hit passages are registered as `P#` evidence at fetch time, so `assess` can cite them without a tool call | Mandatory flag evidence should not depend on the model choosing the right search |
| D-012 | 2026-12-15 | Added run status `approved` for dry-run approvals (evaluation reviewer bot, no booking) | Keeps `booked` meaning a real booking in the mock loan system |
