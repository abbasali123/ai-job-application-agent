"""Typed, validated application settings loaded from environment / .env."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Provider = Literal["openai", "google_genai"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # LLM
    llm_provider: Provider = "openai"
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = Field(0.2, ge=0.0, le=2.0)
    openai_api_key: SecretStr | None = None
    google_api_key: SecretStr | None = None

    # Discovery
    tavily_api_key: SecretStr | None = None
    search_max_results: int = Field(10, ge=1, le=20)
    job_domains: str = (
        "linkedin.com,indeed.com,glassdoor.com,greenhouse.io,lever.co,ashbyhq.com,"
        "workable.com,wellfound.com,remoteok.com,weworkremotely.com"
    )

    # Matching
    max_jobs_assessed: int = Field(8, ge=1, le=30)
    min_match_score: int = Field(40, ge=0, le=100)

    # Database
    database_url: str = "sqlite:///data/job_agent.db"
    auto_create_tables: bool = True

    max_resume_mb: int = Field(5, ge=1, le=25)

    # API
    api_key: SecretStr | None = None
    cors_origins: str = "http://localhost:8501"
    alert_webhook_url: str | None = None

    # LangSmith
    langsmith_tracing: bool = False
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "ai-job-application-agent"
    langsmith_endpoint: str = "https://api.smith.langchain.com"

    log_level: str = "INFO"
    demo_mode: bool = False

    @field_validator(
        "openai_api_key",
        "google_api_key",
        "tavily_api_key",
        "api_key",
        "langsmith_api_key",
        "alert_webhook_url",
        mode="before",
    )
    @classmethod
    def _blank_is_none(cls, value):
        """`KEY=` in .env means 'not set', not an empty value."""
        return None if isinstance(value, str) and not value.strip() else value

    @property
    def domains(self) -> list[str]:
        return [d.strip() for d in self.job_domains.split(",") if d.strip()]

    def missing_credentials(self) -> list[str]:
        if self.demo_mode:
            return []
        problems: list[str] = []
        if self.llm_provider == "openai" and not self.openai_api_key:
            problems.append("OPENAI_API_KEY is not set")
        if self.llm_provider == "google_genai" and not self.google_api_key:
            problems.append("GOOGLE_API_KEY is not set")
        if not self.tavily_api_key:
            problems.append("TAVILY_API_KEY is not set")
        if self.langsmith_tracing and not self.langsmith_api_key:
            problems.append("LANGSMITH_TRACING is true but LANGSMITH_API_KEY is not set")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()


def configure_environment(settings: Settings) -> None:
    """Export keys that LangChain / LangSmith / Tavily SDKs read from os.environ."""
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
    for name, secret in {
        "OPENAI_API_KEY": settings.openai_api_key,
        "GOOGLE_API_KEY": settings.google_api_key,
        "TAVILY_API_KEY": settings.tavily_api_key,
        "LANGSMITH_API_KEY": settings.langsmith_api_key,
    }.items():
        if secret:
            os.environ[name] = secret.get_secret_value()
    os.environ["LANGSMITH_TRACING"] = "true" if settings.langsmith_tracing else "false"
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
