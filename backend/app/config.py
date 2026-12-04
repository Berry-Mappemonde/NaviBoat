from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NAVIBOAT_", env_file=".env")

    database_url: str = "sqlite:///./naviboat.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    psp_fee_percent: float = 0.029
    psp_fee_fixed_eur: float = 0.25

    jwt_secret: str = "dev-only-insecure-jwt-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60 * 24

    oidc_issuer: str | None = None
    oidc_audience: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _coerce_cors(cls, value: object) -> str:
        if isinstance(value, (list, tuple)):
            return ",".join(str(item).strip() for item in value if str(item).strip())
        return str(value)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
