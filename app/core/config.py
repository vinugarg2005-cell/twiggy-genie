from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    database_url: SecretStr
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=60, gt=0)
    eval_enabled: bool = False
    eval_requests_per_minute: int = Field(default=120, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
