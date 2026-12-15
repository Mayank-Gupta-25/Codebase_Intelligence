"""Offline integration-style unit tests for IngestionService with SQLite and local Git."""

from pathlib import Path

import httpx
import pytest
from git import Repo

from app.config.settings import Settings
from app.core.exceptions import ConflictError
from app.ingestion.github_client import GitHubClient
from app.ingestion.service import IngestionService
from app.storage.sqlite_store import SQLiteMetadataStore


def _init_local_repo(repo_dir: Path) -> str:
    repo = Repo.init(repo_dir, initial_branch="main")
    try:
        with repo.config_writer() as cw:
            cw.set_value("user", "name", "Test User")
            cw.set_value("user", "email", "test@example.com")
        (repo_dir / "src").mkdir()
        (repo_dir / "src" / "auth.py").write_text(
            "def login(user):\n    return True\n", encoding="utf-8"
        )
        (repo_dir / "README.md").write_text("# Sample Repo\n", encoding="utf-8")
        repo.index.add(["src/auth.py", "README.md"])
        return repo.index.commit("Initial commit").hexsha
    finally:
        repo.close()


def test_ingestion_service_connect_ingest_and_delete(tmp_path: Path) -> None:
    origin_dir = tmp_path / "origin"
    origin_dir.mkdir()
    expected_sha = _init_local_repo(origin_dir)

    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        sqlite_db_path=tmp_path / "data" / "metadata.db",
        qdrant_path=tmp_path / "data" / "qdrant",
        repos_dir=tmp_path / "data" / "repos",
        graphs_dir=tmp_path / "data" / "graphs",
        bm25_dir=tmp_path / "data" / "bm25",
    )
    settings.ensure_data_directories()

    store = SQLiteMetadataStore(settings.sqlite_db_path)
    store.initialize()

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/demo/sample":
            return httpx.Response(
                200,
                json={
                    "full_name": "demo/sample",
                    "default_branch": "main",
                    "private": False,
                    "size": 100,
                },
            )
        return httpx.Response(404)

    github_client = GitHubClient(transport=httpx.MockTransport(_mock_handler))
    service = IngestionService(
        settings=settings,
        metadata_store=store,
        github_client=github_client,
    )

    repo_record = service.connect_repository("https://github.com/demo/sample")
    assert repo_record.name == "demo/sample"
    assert repo_record.selected_branch == "main"

    # Connecting duplicate URL raises ConflictError
    with pytest.raises(ConflictError):
        service.connect_repository("https://github.com/demo/sample")

    # Ingest using local git repo override (offline)
    summary = service.ingest_repository(
        repo_record.id,
        clone_url_override=str(origin_dir),
    )
    assert summary.commit_sha == expected_sha
    assert summary.persisted_file_count == 2
    assert summary.language_breakdown == {"markdown": 1, "python": 1}

    persisted_repo = store.get_repository(repo_record.id)
    assert persisted_repo is not None
    assert persisted_repo.status == "ingested"
    assert persisted_repo.file_count == 2
    assert persisted_repo.last_indexed_commit_sha == expected_sha

    persisted_files = store.list_files(repo_record.id)
    assert {f.path for f in persisted_files} == {"README.md", "src/auth.py"}

    # Delete removes both SQLite rows and cloned folder
    assert service.delete_repository(repo_record.id) is True
    assert store.get_repository(repo_record.id) is None
    assert not (settings.repos_dir / repo_record.id).exists()
