from pathlib import Path
from typing import Annotated

from pydantic import Field, HttpUrl, SecretStr, StringConstraints, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        hide_input_in_errors=True,
        extra="ignore",
    )

    database_url: SecretStr | None = None
    supabase_url: HttpUrl | None = None
    supabase_publishable_key: SecretStr | None = None
    supabase_jwt_secret: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: HttpUrl = HttpUrl("https://cloud.langfuse.com")
    groq_model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = "llama-3.3-70b-versatile"
    llm_base_url: HttpUrl | None = None
    llm_model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0)

    @field_validator("supabase_url")
    @classmethod
    def validate_supabase_url(cls, url: HttpUrl | None) -> HttpUrl | None:
        if url is None:
            return None
        if any(part is not None for part in (url.username, url.password, url.query, url.fragment)):
            raise ValueError("Use a Supabase URL without credentials, a query, or a fragment")
        if url.scheme != "https" and url.host not in {"localhost", "127.0.0.1", "[::1]"}:
            raise ValueError("Use HTTPS for the Supabase URL unless it points to loopback")
        return url

    @field_validator("llm_base_url")
    @classmethod
    def validate_base_url(cls, url: HttpUrl | None) -> HttpUrl | None:
        if url is not None and any(
            part is not None for part in (url.username, url.password, url.query, url.fragment)
        ):
            raise ValueError("Use a base URL without credentials, a query, or a fragment")
        return url

    @property
    def llm_configured(self) -> bool:
        return self.llm_base_url is not None and self.llm_model is not None
