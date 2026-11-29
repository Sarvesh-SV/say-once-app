from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="dev")
    database_path: str = Field(default="./data/kirana.db")
    jwt_secret: str = Field(default="dev-secret-change-in-production-32bytes")
    jwt_algorithm: str = Field(default="HS256")
    token_ttl_hours: int = Field(default=72)

    llm_provider: str = Field(default="mock")  # "mock" | "openai"
    llm_api_key: str = Field(default="")
    llm_base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta/openai/"
    )
    llm_model: str = Field(default="gemini-flash-lite-latest")
    llm_timeout_seconds: float = Field(default=30.0)

    embedding_provider: str = Field(default="mock")  # "mock" | "bge-m3"
    embedding_model: str = Field(default="BAAI/bge-m3")
    debug_save_audio_dir: str = Field(default="")  # Temporary debug folder; leave empty to disable

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    @property
    def resolved_database_path(self) -> Path:
        path = Path(self.database_path)
        if not path.is_absolute():
            path = Path.cwd() / path
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
