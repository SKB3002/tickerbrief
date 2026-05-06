"""Pydantic Settings-based configuration for the Equity Research Agent.

Responsibilities:
  1. Declare every environment variable the application consumes.
  2. Enforce presence of required fields at startup (app crashes early if missing).
  3. Provide derived helpers (e.g. async database URL) as methods.
  4. Export a module-level singleton so callers import `settings` directly.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or a .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Application
    # ------------------------------------------------------------------
    env: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # ------------------------------------------------------------------
    # Database (required)
    # ------------------------------------------------------------------
    db_host: str = Field(...)
    db_port: int = Field(default=5432)
    db_user: str = Field(...)
    db_password: str = Field(...)
    db_name: str = Field(...)

    # ------------------------------------------------------------------
    # LLM providers (required)
    # ------------------------------------------------------------------
    llm_provider: str = "groq"
    groq_api_key: str = Field(...)
    gemini_api_key: str | None = None  # fallback only — optional for local dev

    # ------------------------------------------------------------------
    # Langfuse — LLM observability (required)
    # ------------------------------------------------------------------
    langfuse_public_key: str = Field(...)
    langfuse_secret_key: str = Field(...)
    langfuse_host: str = "https://cloud.langfuse.com"

    # ------------------------------------------------------------------
    # Embedding provider selection
    # ------------------------------------------------------------------
    embedding_provider: str = "bge"

    # ------------------------------------------------------------------
    # Vector store provider selection
    # ------------------------------------------------------------------
    vector_store_provider: str = "pgvector"

    # ------------------------------------------------------------------
    # URL → text extractor selection (crawl4ai | trafilatura)
    # The unselected provider is automatically used as fallback by
    # get_extractor_chain() — see app/services/extraction/factory.py.
    # ------------------------------------------------------------------
    extractor_provider: str = "crawl4ai"

    # ------------------------------------------------------------------
    # Web search — Google CSE primary, DDG automatic fallback
    # CSE: 100 free queries/day. Leave both fields empty to skip CSE
    # entirely and rely on DDG only.
    # ------------------------------------------------------------------
    google_cse_api_key: str | None = None
    google_cse_id: str | None = None

    # ------------------------------------------------------------------
    # Optional third-party integrations
    # ------------------------------------------------------------------
    tavily_api_key: str | None = None  # legacy — no longer in default chain
    companies_house_api_key: str | None = None
    newsapi_key: str | None = None
    alpha_vantage_api_key: str | None = None

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def get_async_database_url(self) -> str:
        """Return an asyncpg-compatible PostgreSQL connection URL."""
        return (
            f"postgresql+asyncpg://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


settings = Settings()
