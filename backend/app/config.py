from typing import Literal, Self

from pydantic import AnyHttpUrl, PositiveInt, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NAVIBOAT_", env_file=".env", hide_input_in_errors=True
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./naviboat.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,https://naviboat.onrender.com"
    demo_seed_enabled: bool | None = None
    blue_intelligence_partner_snapshot: str | None = None
    blue_intelligence_partner_commit: str | None = None
    psp_fee_percent: float = 0.029
    psp_fee_fixed_eur: float = 0.25

    jwt_secret: SecretStr = SecretStr(DEV_JWT_SECRET)
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60 * 24

    oidc_issuer: str | None = None
    oidc_audience: str | None = None

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    otel_exporter_otlp_endpoint: AnyHttpUrl | None = None
    otel_service_name: str = "naviboat-api"

    public_read_ip_minute_requests: PositiveInt = 600
    public_read_minute_requests: PositiveInt = 20_000
    map_tile_ip_minute_requests: PositiveInt = 1_200
    map_tile_minute_requests: PositiveInt = 30_000
    agent_ingress_ip_minute_requests: PositiveInt = 30
    agent_ingress_minute_requests: PositiveInt = 300
    agent_provider_key: SecretStr | None = None
    agent_provider_url: str = "https://eu.api.otari.ai/api/v1"
    agent_provider_model: str = "alibaba/qwen3.8-flash"
    agent_ip_minute_requests: PositiveInt = 20
    agent_ip_day_requests: PositiveInt = 150
    agent_ip_day_tokens: PositiveInt = 1_500_000
    agent_day_requests: PositiveInt = 1000
    agent_day_tokens: PositiveInt = 10_000_000

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _coerce_cors(cls, value: object) -> str:
        if isinstance(value, (list, tuple)):
            return ",".join(str(item).strip() for item in value if str(item).strip())
        return str(value)

    @field_validator("database_url")
    @classmethod
    def _use_psycopg(cls, value: str) -> str:
        # Managed PostgreSQL connection strings omit the SQLAlchemy driver.
        if value.startswith(("postgres://", "postgresql://")):
            return f"postgresql+psycopg://{value.split('://', 1)[1]}"
        return value

    @field_validator("otel_exporter_otlp_endpoint", mode="before")
    @classmethod
    def _empty_collector(cls, value: object) -> object:
        return None if value == "" else value

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def seed_demo_on_startup(self) -> bool:
        if self.demo_seed_enabled is not None:
            return self.demo_seed_enabled
        return self.environment != "production"

    @model_validator(mode="after")
    def _validate_production_secret(self) -> Self:
        if self.environment == "production":
            secret = self.jwt_secret.get_secret_value()
            if secret.strip() == DEV_JWT_SECRET or len(secret.strip().encode()) < 32:
                raise ValueError("NAVIBOAT_JWT_SECRET must be a unique secret of at least 32 bytes")
        return self


settings = Settings()
