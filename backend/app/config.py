from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NAVIBOAT_", env_file=".env")

    database_url: str = "sqlite:///./naviboat.db"
    psp_fee_percent: float = 0.029
    psp_fee_fixed_eur: float = 0.25


settings = Settings()
