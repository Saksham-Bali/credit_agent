"""Loads policy.yaml once."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

POLICY_PATH = Path(__file__).with_name("policy.yaml")


@lru_cache
def load_policy() -> dict:
    return yaml.safe_load(POLICY_PATH.read_text(encoding="utf-8"))


def in_ranges(x: int, ranges: list[list[int]]) -> bool:
    return any(lo <= x <= hi for lo, hi in ranges)


def sector_group(sic: int, policy: dict | None = None) -> str:
    p = policy or load_policy()
    for g in ("S", "C"):
        if in_ranges(sic, p["sector_groups"][g]["sic"]):
            return g
    return "G"


def group_limits(group: str, policy: dict | None = None) -> dict:
    p = policy or load_policy()
    return p["sector_groups"][group]
