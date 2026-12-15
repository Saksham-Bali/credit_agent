"""Point-in-time fact selection, period classification and anchors."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from app.schemas import Fact

# H1/9M windows widened (from 170-195 / 260-285) to fit 12-week-quarter calendars (e.g. Costco: H1 168 days, 9M 252 days).
BUCKETS = {"Q": (80, 100), "H1": (160, 200), "9M": (245, 290), "FY": (345, 385)}
YTD_KINDS = ("Q", "H1", "9M")

Period = tuple[date, date]


def classify(start: date | None, end: date) -> str:
    if start is None:
        return "instant"
    d = (end - start).days
    for kind, (lo, hi) in BUCKETS.items():
        if lo <= d <= hi:
            return kind
    return "other"


class FactSet:
    """Usable facts (filed <= as_of), de-duplicated to the latest restatement known at as_of."""

    def __init__(self, facts: list[Fact], as_of: date):
        self.as_of = as_of
        best: dict[tuple, Fact] = {}
        for f in facts:
            if f.filed > as_of:
                continue
            key = (f.tag, f.start, f.end)
            cur = best.get(key)
            if cur is None or (f.filed, f.accn) > (cur.filed, cur.accn):
                best[key] = f
        self.lookup = best
        self.by_tag: dict[str, list[Fact]] = defaultdict(list)
        for f in best.values():
            self.by_tag[f.tag].append(f)
        self.tags = set(self.by_tag)

    def get(self, tag: str, start: date | None, end: date, tol: int = 3) -> Fact | None:
        f = self.lookup.get((tag, start, end))
        if f is not None or tol == 0:
            return f
        best = None
        for g in self.by_tag.get(tag, []):
            if (g.start is None) != (start is None):
                continue
            if abs((g.end - end).days) > tol:
                continue
            if start is not None and abs((g.start - start).days) > tol:  # type: ignore[operator]
                continue
            if best is None or abs((g.end - end).days) < abs((best.end - end).days):
                best = g
        return best

    def has_any(self, tags) -> bool:
        return any(t in self.tags for t in tags)

    def duration_periods(self, tags, kinds, forms_prefix: str | None = None) -> set[tuple[date, date, str]]:
        out = set()
        for t in tags:
            for f in self.by_tag.get(t, []):
                if f.start is None:
                    continue
                k = classify(f.start, f.end)
                if k in kinds and (forms_prefix is None or f.form.startswith(forms_prefix)):
                    out.add((f.start, f.end, k))
        return out

    def instant_dates(self, tag: str) -> list[date]:
        return sorted({f.end for f in self.by_tag.get(tag, []) if f.start is None})


@dataclass
class Anchors:
    fy: Period | None = None
    fy_prior: Period | None = None
    fy_prior2: Period | None = None
    ytd: Period | None = None
    ytd_kind: str | None = None
    ytd_prior: Period | None = None
    bs_date: date | None = None
    annual_bs_date: date | None = None


def _prior_fy(fy_periods: set[tuple[date, date, str]], ref: Period) -> Period | None:
    cands = [(s, e) for s, e, _ in fy_periods if 350 <= (ref[1] - e).days <= 380]
    if not cands:
        return None
    target = ref[0]
    return min(cands, key=lambda p: (abs((target - p[1]).days), -p[1].toordinal()))


def compute_anchors(fs: FactSet, core_duration_tags: list[str], assets_tag: str = "Assets") -> Anchors:
    a = Anchors()
    fy_10k = fs.duration_periods(core_duration_tags, {"FY"}, forms_prefix="10-K")
    fy_any = fs.duration_periods(core_duration_tags, {"FY"})
    if fy_10k or fy_any:
        src = fy_10k or fy_any
        s, e, _ = max(src, key=lambda p: (p[1], -(p[1] - p[0]).days))
        a.fy = (s, e)
        a.fy_prior = _prior_fy(fy_any, a.fy)
        if a.fy_prior:
            a.fy_prior2 = _prior_fy(fy_any, a.fy_prior)
        ytd = [
            (s2, e2, k) for s2, e2, k in fs.duration_periods(core_duration_tags, set(YTD_KINDS))
            if 0 <= (s2 - a.fy[1]).days <= 7
        ]
        if ytd:
            s2, e2, k = max(ytd, key=lambda p: (p[1], (p[1] - p[0]).days))
            a.ytd, a.ytd_kind = (s2, e2), k
            prior = [
                (s3, e3) for s3, e3, k3 in fs.duration_periods(core_duration_tags, {k})
                if abs((s3 - a.fy[0]).days) <= 7 and 350 <= (e2 - e3).days <= 380
            ]
            if prior:
                a.ytd_prior = max(prior, key=lambda p: p[1])
            else:
                a.ytd, a.ytd_kind = None, None
    dates = [d for d in fs.instant_dates(assets_tag) if d <= fs.as_of]
    if dates:
        a.bs_date = dates[-1]
    if a.fy:
        a.annual_bs_date = a.fy[1]
    return a
