"""Runtime configuration. Values come from the environment, never from the UI."""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_INGEST_SECRETS = {
    "dev-ingest-secret-change-me",
    "change-me-local-only",
    "REEMPLAZAR_CON_VALOR_ALEATORIO",
    "",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    database_url: str = "sqlite+aiosqlite:///./data/zentriks.db"
    allowed_targets: str = "127.0.0.1,localhost,agent-demo,tools-demo"
    demo_agent_url: str = "http://127.0.0.1:8081/invoke"
    demo_tools_url: str = "http://127.0.0.1:8082"
    chaos_proxy_upstream: str = ""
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

    @model_validator(mode="after")
    def _require_real_secret_outside_local(self) -> "Settings":
        if self.app_env.strip().lower() != "local" and self.ingest_secret.strip() in DEFAULT_INGEST_SECRETS:
            raise ValueError(
                f"INGEST_SECRET tiene el valor por defecto y APP_ENV={self.app_env!r}. "
                "Define un valor aleatorio en .env (por ejemplo: python -c \"import secrets; print(secrets.token_hex(32))\") "
                "o usa APP_ENV=local solo en tu máquina."
            )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_key.strip() and self.llm_provider.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
