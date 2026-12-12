"""Unit tests for Pydantic environment settings and directory initialization."""

from pathlib import Path

from app.config.settings import Settings


def test_default_settings_match_cpu_and_cloud_first_preferences(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        sqlite_db_path=tmp_path / "data" / "metadata.db",
        qdrant_path=tmp_path / "data" / "qdrant",
        repos_dir=tmp_path / "data" / "repos",
        graphs_dir=tmp_path / "data" / "graphs",
        bm25_dir=tmp_path / "data" / "bm25",
    )

    assert settings.embedding_provider == "fastembed"
    assert settings.embedding_model == "BAAI/bge-small-en-v1.5"
    assert settings.reasoning_provider == "gemini"
    assert settings.classifier_provider == "groq"
    assert settings.fallback_llm_provider == "ollama"
    assert settings.github_token is None

    settings.ensure_data_directories()
    assert settings.data_dir.is_dir()
    assert settings.qdrant_path.is_dir()
    assert settings.repos_dir.is_dir()
    assert settings.graphs_dir.is_dir()
    assert settings.bm25_dir.is_dir()


def test_blank_secret_strings_normalize_to_none() -> None:
    settings = Settings(
        _env_file=None,
        github_token="   ",
        gemini_api_key="",
        groq_api_key=" ",
        openrouter_api_key="",
    )
    assert settings.github_token is None
    assert settings.gemini_api_key is None
    assert settings.groq_api_key is None
    assert settings.openrouter_api_key is None
