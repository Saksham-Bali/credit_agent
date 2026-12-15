"""Evaluation metrics with Wilson 95% intervals."""

from __future__ import annotations

import math


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float | None, float | None, float | None]:
    if n == 0:
        return None, None, None
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return p, max(0.0, center - half), min(1.0, center + half)


def flagged(result: dict) -> bool:
    """Flagged = refer/decline, or final rating 8 or worse."""
    rec = result.get("recommendation")
    fr = result.get("final_rating")
    return rec in ("refer", "decline") or (fr is not None and fr >= 8) or bool(result.get("flagged_override"))


def backtest_metrics(results: list[dict]) -> dict:
    dist = [r for r in results if r["role"] == "distressed"]
    healthy = [r for r in results if r["role"] == "healthy"]
    tp = sum(flagged(r) for r in dist)
    tn = sum(not flagged(r) for r in healthy)
    rec = wilson(tp, len(dist))
    spec = wilson(tn, len(healthy))
    ba = None if rec[0] is None or spec[0] is None else (rec[0] + spec[0]) / 2
    return {"n_distressed": len(dist), "n_healthy": len(healthy), "tp": tp, "tn": tn,
            "recall": rec, "specificity": spec, "balanced_accuracy": ba}
