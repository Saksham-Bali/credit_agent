"""Pre-fetch and index the demo companies' latest filings: python -m scripts.warm_cache TGT JNJ COST"""

from __future__ import annotations

import sys
import time
from datetime import date

from app.config import get_settings
from app.knowledge.filing_search import build_or_load
from scripts._common import provider, resolve_cik


def main() -> None:
    p = provider()
    s = get_settings()
    for t in sys.argv[1:]:
        t0 = time.time()
        cik, name = resolve_cik(p, t)
        p.facts(cik, date.today())
        tenk = p.filings(cik, date.today(), {"10-K", "10-K/A"})
        if not tenk:
            print(f"{t}: no 10-K")
            continue
        ref = tenk[0]
        secs = p.sections(cik, ref.accession, ref.form)
        idx = build_or_load(secs, {"accession": ref.accession, "form": ref.form, "filed": ref.filing_date.isoformat()},
                            s.cache_dir / "filing_index")
        print(f"{t} {name}: {len(idx.chunks)} chunks, extraction {secs.get('_extraction')}, {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
