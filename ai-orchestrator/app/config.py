from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings come from environment variables (or a local .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: SecretStr
    business_api_url: str = "http://localhost:8090"
    redis_url: str = "redis://localhost:56379/0"
    log_level: str = "INFO"
