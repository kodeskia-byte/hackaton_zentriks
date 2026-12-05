"""Runtime configuration. Values come from the environment, never from the UI."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    database_url: str = "sqlite+aiosqlite:///./data/zentriks.db"
    allowed_targets: str = "127.0.0.1,localhost,agent-demo,tools-demo"
    demo_agent_url: str = "http://127.0.0.1:8081/invoke"
    demo_tools_url: str = "http://127.0.0.1:8082"
    ingest_secret: str = "dev-ingest-secret-change-me"
    max_vus: int = 20
    max_tasks: int = 1000
    max_duration_seconds: int = 180
    max_rps: int = 50
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"
    llm_provider: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    llm_max_calls: int = 5
    llm_max_tokens: int = 2000
    version: str = "0.1.0"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_key.strip() and self.llm_provider.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
