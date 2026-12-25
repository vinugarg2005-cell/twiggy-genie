from functools import lru_cache
from itertools import pairwise
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    serve_frontend: bool = False
    llm_limits_enabled: bool = False
    llm_user_per_minute: int = Field(20, gt=0)
    llm_user_per_day: int = Field(200, gt=0)
    llm_global_per_day: int = Field(2000, gt=0)
    llm_max_concurrent: int = Field(8, gt=0)
    agent_enabled: bool = True
    llm_provider: Literal["openai"] = "openai"
    llm_model: str = "gpt-5.4-mini"
    openai_api_key: SecretStr | None = None
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    agent_max_iterations: int = Field(8, ge=1, le=20)
    agent_max_tool_calls: int = Field(12, ge=1, le=50)
    agent_llm_timeout_seconds: int = Field(30, gt=0)
    agent_mcp_timeout_seconds: int = Field(15, gt=0)
    agent_run_timeout_seconds: int = Field(90, gt=0)
    agent_approval_ttl_seconds: int = Field(300, gt=0)

    @field_validator("mcp_server_url")
    @classmethod
    def trusted_endpoint(cls, value):
        url = urlsplit(value)
        local = url.hostname in {"127.0.0.1", "localhost", "::1"}
        if (
            not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or url.path != "/mcp"
            or not (url.scheme == "https" or (local and url.scheme == "http"))
        ):
            raise ValueError("Use HTTPS or loopback HTTP with the exact /mcp path")
        return value

    database_url: SecretStr

    @field_validator("database_url", mode="before")
    @classmethod
    def postgres_driver(cls, value):
        raw = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
        if raw.startswith(("postgres://", "postgresql://")):
            raw = "postgresql+psycopg://" + raw.split("://", 1)[1]
        return SecretStr(raw)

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
