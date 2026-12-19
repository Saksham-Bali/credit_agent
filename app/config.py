"""Runtime configuration, read from environment variables and `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_model: str = ""
    fallback_model: str = ""
    judge_model: str = ""
    probe_model: str = ""
    local_model: str = ""
    google_api_key: str = ""
    groq_api_key: str = ""
    llm_rpm: int = 10
    judge_rpm: int = 25
    llm_cache: str = "on"
    max_llm_calls_per_run: int = 12

    sec_user_agent: str = ""
    edgar_identity: str = ""
    fred_api_key: str = ""

    data_mode: str = "live"  # live | snapshot
    data_dir: Path = Path("./data")
    cache_dir: Path = Path("./.cache")
    var_dir: Path = Path("./var")

    api_key: str = "change-me"
    api_base_url: str = "http://localhost:8000"
    los_base_url: str = "http://localhost:8001"
    run_timeout_seconds: int = 180
    rate_limit_per_minute: int = 20
    log_level: str = "INFO"
    otel_exporter_otlp_endpoint: str = ""
    access_code: str = ""
    daily_llm_call_cap: int = 300
    offline_demo: bool = False  # OFFLINE_DEMO=on: preset requests, snapshots, recorded model responses

    @property
    def db_path(self) -> Path:
        return self.var_dir / "app.db"

    @property
    def checkpoint_path(self) -> Path:
        return self.var_dir / "checkpoints.db"

    @property
    def chroma_dir(self) -> Path:
        return self.var_dir / "chroma"

    @property
    def snapshot_dir(self) -> Path:
        return self.data_dir / "snapshots"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent
