"""Runtime configuration. Values come from the environment, never from the UI."""

import re
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_INGEST_SECRETS = {
    "dev-ingest-secret-change-me",
    "change-me-local-only",
    "REEMPLAZAR_CON_VALOR_ALEATORIO",
    "",
}

ALERT_MODES = {"mock", "twilio_say", "twilio_eleven_tts", "eleven_agent"}
E164 = re.compile(r"^\+[1-9]\d{7,14}$")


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
    # Runs que pueden correr a la vez. El chaos de tools-demo va por run_id, así que no se pisan.
    max_active_runs: int = 3
    max_tasks: int = 1000
    max_duration_seconds: int = 180
    max_rps: int = 50
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"
    llm_provider: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    # Origen público de la consola en la LAN (p. ej. http://192.168.1.50:8080); se suma a CORS_ORIGINS.
    public_origin: str = ""
    llm_max_calls: int = 5
    llm_max_tokens: int = 2000
    version: str = "0.1.0"
    # Alertas por llamada. Default seguro: mock (sin red).
    alert_mode: str = "mock"
    alert_to_number: str = ""
    alert_on_gate_fail: bool = True
    alert_error_rate_threshold: float = 0.20
    alert_p95_ms_threshold: float = 2000
    alert_on_run_failed: bool = True
    alert_on_demo_runs: bool = True
    alert_cooldown_seconds: int = 600
    alert_max_calls_per_hour: int = 3
    alert_ring_timeout_seconds: int = 30
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_tts_model: str = "eleven_multilingual_v2"
    elevenlabs_agent_id: str = ""
    elevenlabs_agent_phone_number_id: str = ""
    elevenlabs_allow_override: bool = False
    # Voces de la sala de agentes: "stress=<voice_id>,chaos=<voice_id>,..." (si falta, usa ELEVENLABS_VOICE_ID).
    meeting_voices: str = ""
    public_base_url: str = ""
    # API para integraciones (docs/api.md): off | writes | all. Default off para no romper la demo local.
    api_auth: str = "off"
    api_rate_limit_per_min: int = 60
    # Webhooks: hosts permitidos (coma). Vacío = solo los de ALLOWED_TARGETS.
    webhook_allowed_hosts: str = ""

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
        items = [item.strip().rstrip("/") for item in self.cors_origins.split(",") if item.strip()]
        if self.public_origin.strip():
            items.append(self.public_origin.strip().rstrip("/"))
        return items

    @property
    def cors_origin_regex(self) -> str | None:
        """Entradas con comodín (p. ej. http://*.local:8080) como una sola regex para CORS."""
        patterns = [re.escape(item).replace(r"\*", r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*") for item in self.cors_origin_list if "*" in item]
        return "^(?:" + "|".join(patterns) + ")$" if patterns else None

    def origin_allowed(self, origin: str) -> bool:
        origin = origin.rstrip("/")
        if origin in self.cors_origin_list:
            return True
        regex = self.cors_origin_regex
        return bool(regex and re.match(regex, origin))

    def _alert_missing_for(self, mode: str) -> list[str]:
        def blank(name: str) -> bool:
            return not str(getattr(self, name.lower())).strip()

        to_number = [] if E164.match(self.alert_to_number.strip()) else ["ALERT_TO_NUMBER"]
        twilio = [name for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER") if blank(name)]
        if mode == "twilio_say":
            return to_number + twilio
        if mode == "twilio_eleven_tts":
            eleven = [name for name in ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "PUBLIC_BASE_URL") if blank(name)]
            return to_number + twilio + eleven
        if mode == "eleven_agent":
            eleven = [name for name in ("ELEVENLABS_API_KEY", "ELEVENLABS_AGENT_ID", "ELEVENLABS_AGENT_PHONE_NUMBER_ID") if blank(name)]
            return to_number + eleven
        return []

    @property
    def api_auth_mode(self) -> str:
        mode = self.api_auth.strip().lower()
        return mode if mode in {"off", "writes", "all"} else "off"

    @property
    def alert_requested_mode(self) -> str:
        mode = self.alert_mode.strip().lower()
        return mode if mode in ALERT_MODES else "mock"

    @property
    def alert_missing(self) -> list[str]:
        """Names (never values) of the variables the requested mode still needs."""
        return self._alert_missing_for(self.alert_requested_mode)

    @property
    def alert_ready(self) -> bool:
        return not self.alert_missing

    @property
    def alert_effective_mode(self) -> str:
        requested = self.alert_requested_mode
        if self.alert_ready:
            return requested
        # twilio_eleven_tts degrada a twilio_say si Twilio está completo; cualquier otro caso cae a mock.
        if requested == "twilio_eleven_tts" and not self._alert_missing_for("twilio_say"):
            return "twilio_say"
        return "mock"

    @property
    def llm_configured(self) -> bool:
        provider = self.llm_provider.strip().lower()
        if provider == "openai_compatible":
            # Endpoint local compatible con OpenAI (p. ej. Ollama): la clave es opcional.
            return bool(self.llm_base_url.strip())
        return bool(self.llm_api_key.strip() and provider)


@lru_cache
def get_settings() -> Settings:
    return Settings()
