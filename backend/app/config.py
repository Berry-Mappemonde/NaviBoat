from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NAVIBOAT_", env_file=".env")

    database_url: str = "sqlite:///./naviboat.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    psp_fee_percent: float = 0.029
    psp_fee_fixed_eur: float = 0.25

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
