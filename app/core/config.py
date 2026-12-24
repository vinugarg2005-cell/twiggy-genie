from functools import lru_cache
from itertools import pairwise

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    database_url: SecretStr
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=60, gt=0)
    eval_enabled: bool = False
    eval_requests_per_minute: int = Field(default=120, gt=0)
    delivery_speed_kmph: float = Field(default=25, gt=0, allow_inf_nan=False)
    confirmation_ttl_seconds: int = Field(default=300, gt=0)
    simulation_seconds: tuple[int, int, int, int] = (30, 90, 180, 300)
    mcp_allowed_hosts: list[str] = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    mcp_allowed_origins: list[str] = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]

    @field_validator("simulation_seconds")
    @classmethod
    def increasing_times(cls, times):
        if times[0] <= 0 or any(a >= b for a, b in pairwise(times)):
            raise ValueError("Use four positive, strictly increasing offsets")
        return times


@lru_cache
def get_settings() -> Settings:
    return Settings()
