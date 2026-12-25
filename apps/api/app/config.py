from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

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
    automation_kill_switch: bool = False  # stops every automatic change, everywhere
    demo_shipments: int = 500  # split 70/30 between the two demo organizations

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure and self.env not in ("local", "test")


settings = Settings()
