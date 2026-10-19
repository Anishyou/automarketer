from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://automarketer:automarketer@localhost:5432/automarketer"
    log_level: str = "INFO"
    providers: Literal["fake", "real"] = "fake"


@lru_cache
def get_settings() -> Settings:
    return Settings()
