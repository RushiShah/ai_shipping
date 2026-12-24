from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Local development defaults; real deployments set these in the environment.
    database_url: str = "postgresql+psycopg://logistics_app:app_dev@127.0.0.1:5433/logistics"
    migration_database_url: str = (
        "postgresql+psycopg://logistics_owner:owner_dev@127.0.0.1:5433/logistics"
    )
    env: str = "local"
    cookie_secure: bool = True
    demo_password: str = "DemoPass!2026"
    demo_shipments: int = 500  # split 70/30 between the two demo organizations

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure and self.env not in ("local", "test")


settings = Settings()
