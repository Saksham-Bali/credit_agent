"""Render kb/policy/*.md from app/policy/policy.yaml.  Usage: python -m scripts.render_policy"""

from __future__ import annotations

from app.config import project_root
from app.policy.render import render_all


def main() -> None:
    out = project_root() / "kb" / "policy"
    out.mkdir(parents=True, exist_ok=True)
    for name, text in render_all().items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        print("wrote", out / name)


if __name__ == "__main__":
    main()
