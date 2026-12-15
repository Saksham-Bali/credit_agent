"""Parsing of SEC submissions JSON (company metadata and filing list, with paging)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date


def submissions_url(cik: int) -> str:
    return f"https://data.sec.gov/submissions/CIK{cik:010d}.json"


def page_url(name: str) -> str:
    return f"https://data.sec.gov/submissions/{name}"


def filing_index_url(cik: int, accession: str) -> str:
    nodash = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{nodash}/{accession}-index.htm"


def document_url(cik: int, accession: str, primary_document: str) -> str:
    nodash = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{nodash}/{primary_document}"


@dataclass
class FilingRef:
    accession: str
    form: str
    filing_date: date
    report_date: date | None
    items: str
    primary_document: str

    def to_dict(self) -> dict:
        d = asdict(self)
        d["filing_date"] = self.filing_date.isoformat()
        d["report_date"] = self.report_date.isoformat() if self.report_date else None
        return d

    @classmethod
    def from_dict(cls, d: dict) -> FilingRef:
        return cls(
            accession=d["accession"], form=d["form"], filing_date=date.fromisoformat(d["filing_date"]),
            report_date=date.fromisoformat(d["report_date"]) if d.get("report_date") else None,
            items=d.get("items") or "", primary_document=d.get("primary_document") or "",
        )


def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def parse_filing_block(block: dict) -> list[FilingRef]:
    out = []
    acc = block.get("accessionNumber", [])
    for i in range(len(acc)):
        fd = _parse_date(block["filingDate"][i])
        if fd is None:
            continue
        out.append(
            FilingRef(
                accession=acc[i],
                form=block["form"][i],
                filing_date=fd,
                report_date=_parse_date((block.get("reportDate") or [None] * len(acc))[i]),
                items=(block.get("items") or [""] * len(acc))[i] or "",
                primary_document=(block.get("primaryDocument") or [""] * len(acc))[i] or "",
            )
        )
    return out


def entity_summary(sub: dict) -> dict:
    return {
        "cik": int(sub.get("cik", 0)),
        "name": sub.get("name", ""),
        "former_names": [f.get("name") for f in sub.get("formerNames", []) if f.get("name")],
        "tickers": sub.get("tickers", []),
        "sic": int(sub["sic"]) if str(sub.get("sic", "")).isdigit() else 0,
        "sic_description": sub.get("sicDescription", "") or "",
    }
