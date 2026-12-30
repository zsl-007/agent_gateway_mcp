from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    database_url: str = "postgresql+psycopg://agent_gateway:change-me@localhost:5432/agent_gateway"
    app_secret_key: str = Field(min_length=32)
    session_ttl_hours: int = 168
    cookie_secure: bool = True
    storage_path: Path = Path("/data")


@lru_cache
def get_settings() -> Settings:
    return Settings()
