from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

# Passwords that are written down in this repository.
_PUBLISHED = {"app_dev", "owner_dev", "worker_dev", "postgres"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,  # inputs hold passwords
    )

    # Local development defaults; real deployments set these in the environment.
    database_url: str = "postgresql+psycopg://logistics_app:app_dev@127.0.0.1:5433/logistics"
    migration_database_url: str = (
        "postgresql+psycopg://logistics_owner:owner_dev@127.0.0.1:5433/logistics"
    )
    worker_database_url: str = (
        "postgresql+psycopg://logistics_worker:worker_dev@127.0.0.1:5433/logistics"
    )
    document_storage_dir: Path = Path(__file__).resolve().parents[3] / "var" / "documents"
    document_retry_delays: list[int] = [10, 60]
    env: str = "local"
    cookie_secure: bool = True
    demo_password: str = "DemoPass!2026"
    assistant_questions_per_minute: int = 20
    assistant_retention_days: int = 90
    # "claude" lets a model choose the lookups; "rules" needs no key.
    assistant_planner: Literal["rules", "claude"] = "rules"
    assistant_model: str = "claude-opus-5-6"
    anthropic_api_key: str = ""
    automation_kill_switch: bool = False  # stops every automatic change, everywhere
    demo_shipments: int = 500  # split 70/30 between the two demo organizations
    requests_per_minute: int = 600  # per session or address; 0 turns the limit off
    metrics_token: str = ""  # empty: there is no metrics endpoint
    client_ip_header: str = ""  # set only behind a proxy that overwrites it

    @model_validator(mode="after")
    def _safe_in_production(self):
        """Refuse to start rather than run with something anyone could guess."""
        if self.env != "production":
            return self
        problems = []
        if "database_url" not in self.model_fields_set:
            problems.append("DATABASE_URL is not set")
        for name in ("database_url", "worker_database_url", "migration_database_url"):
            if name not in self.model_fields_set:
                continue
            try:
                password = make_url(getattr(self, name)).password or ""
            except ArgumentError:
                problems.append(f"{name.upper()} is not a database URL")
                continue
            if password in _PUBLISHED or len(password) < 12:
                problems.append(f"{name.upper()} needs its own password of 12 characters or more")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be on")
        if self.metrics_token and len(self.metrics_token) < 20:
            problems.append("METRICS_TOKEN needs 20 characters or more")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure and self.env not in ("local", "test")


settings = Settings()
