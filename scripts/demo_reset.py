"""Delete local run state (app.db, checkpoints, LOS db) before a demo. Keeps the SEC/LLM caches."""

from __future__ import annotations

from app.config import get_settings


def main() -> None:
    v = get_settings().var_dir
    for name in ("app.db", "checkpoints.db", "los.db"):
        for suffix in ("", "-wal", "-shm"):
            p = v / (name + suffix)
            if p.exists():
                p.unlink()
                print("deleted", p)


if __name__ == "__main__":
    main()
