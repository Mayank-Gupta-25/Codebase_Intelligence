"""Environment-driven application configuration using Pydantic Settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized, typed configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "Codebase Intelligence Platform"
    app_env: Literal["development", "testing", "production"] = "development"
    debug: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["console", "json"] = "console"

    # Server & CORS
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Storage paths
    data_dir: Path = Path("./data")
    sqlite_db_path: Path = Path("./data/metadata.db")
    qdrant_path: Path = Path("./data/qdrant")
    repos_dir: Path = Path("./data/repos")
    graphs_dir: Path = Path("./data/graphs")
    bm25_dir: Path = Path("./data/bm25")

    # Repository ingestion & safety limits
    max_repo_size_mb: int = Field(default=250, ge=1, le=5000)
    max_file_size_kb: int = Field(default=512, ge=1, le=10240)
    max_files_per_repo: int = Field(default=5000, ge=10, le=100000)
    clone_timeout_seconds: int = Field(default=180, ge=10, le=1800)
    github_token: str | None = Field(default=None)

    # Embeddings (CPU-first via FastEmbed)
    embedding_provider: Literal["fastembed", "ollama"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_batch_size: int = Field(default=32, ge=1, le=256)

    # Reranking
    reranker_provider: Literal["fastembed", "heuristic", "none"] = "fastembed"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    reranker_top_k: int = Field(default=10, ge=1, le=100)

    # LLM role routing (Gemini / Groq / OpenRouter primary; Ollama optional fallback)
    reasoning_provider: Literal["gemini", "groq", "openrouter", "ollama"] = "gemini"
    reasoning_model: str = "gemini-2.5-flash"

    classifier_provider: Literal["gemini", "groq", "openrouter", "ollama"] = "groq"
    classifier_model: str = "llama-3.1-8b-instant"

    fallback_llm_provider: Literal["gemini", "groq", "openrouter", "ollama", "none"] = "ollama"
    fallback_llm_model: str = "qwen2.5-coder:7b"

    llm_timeout_seconds: int = Field(default=60, ge=5, le=600)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_temperature: float = Field(default=0.1, ge=0.0, le=1.0)

    # Provider credentials (never hardcoded)
    gemini_api_key: str | None = Field(default=None)
    groq_api_key: str | None = Field(default=None)
    openrouter_api_key: str | None = Field(default=None)
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    ollama_base_url: str = "http://127.0.0.1:11434"

    # Retrieval & graph traversal defaults
    hybrid_lexical_weight: float = Field(default=0.45, ge=0.0, le=1.0)
    hybrid_semantic_weight: float = Field(default=0.55, ge=0.0, le=1.0)
    rrf_k: int = Field(default=60, ge=1, le=200)
    graph_max_depth: int = Field(default=3, ge=1, le=10)
    graph_max_nodes: int = Field(default=40, ge=5, le=500)
    agent_max_iterations: int = Field(default=2, ge=1, le=5)
    context_max_tokens: int = Field(default=6000, ge=500, le=128000)
    rate_limit_requests_per_minute: int = Field(default=60, ge=0, le=10000)

    @field_validator(
        "github_token",
        "gemini_api_key",
        "groq_api_key",
        "openrouter_api_key",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def ensure_data_directories(self) -> None:
        """Create required local runtime directories if they do not exist."""
        for directory in (
            self.data_dir,
            self.sqlite_db_path.parent,
            self.qdrant_path,
            self.repos_dir,
            self.graphs_dir,
            self.bm25_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
