"""Unit tests for SQLiteMetadataStore schema, CRUD, and cascade behavior."""

from pathlib import Path

import pytest

from app.core.exceptions import StorageError
from app.storage.interfaces import (
    ChunkRecord,
    FileRecord,
    IndexingJobRecord,
    RepositoryRecord,
    SymbolRecord,
    SymbolRelationRecord,
)
from app.storage.sqlite_store import SQLiteMetadataStore


def test_sqlite_store_repository_and_job_lifecycle(tmp_path: Path) -> None:
    store = SQLiteMetadataStore(tmp_path / "test.db")
    store.initialize()
    assert store.health_check() is True

    repo = RepositoryRecord(
        id="repo-1",
        name="psf/requests",
        url="https://github.com/psf/requests.git",
        default_branch="main",
        selected_branch="main",
    )
    store.create_repository(repo)

    fetched = store.get_repository("repo-1")
    assert fetched is not None
    assert fetched.name == "psf/requests"
    assert fetched.status == "connected"

    updated = store.update_repository("repo-1", status="indexed", file_count=42)
    assert updated is not None
    assert updated.status == "indexed"
    assert updated.file_count == 42

    job = IndexingJobRecord(id="job-1", repo_id="repo-1", mode="full")
    store.create_indexing_job(job)
    store.update_indexing_job("job-1", status="completed", progress_pct=100.0)

    latest = store.get_latest_indexing_job("repo-1")
    assert latest is not None
    assert latest.status == "completed"
    assert latest.progress_pct == 100.0

    # Insert file, symbol, chunk, relation and verify cascade delete
    store.upsert_file(
        FileRecord(
            id="file-1",
            repo_id="repo-1",
            path="src/requests/api.py",
            language="python",
            size_bytes=1200,
            line_count=45,
            content_hash="abc123",
        )
    )
    store.insert_symbols(
        [
            SymbolRecord(
                id="sym-1",
                repo_id="repo-1",
                file_id="file-1",
                name="request",
                qualified_name="requests.api.request",
                symbol_type="function",
                start_line=10,
                end_line=30,
                start_byte=100,
                end_byte=500,
            )
        ]
    )
    store.insert_chunks(
        [
            ChunkRecord(
                id="chunk-1",
                repo_id="repo-1",
                file_id="file-1",
                symbol_id="sym-1",
                chunk_type="function",
                content="def request(method, url): ...",
                content_hash="hash-1",
                start_line=10,
                end_line=30,
                start_byte=100,
                end_byte=500,
            )
        ]
    )
    store.insert_relations(
        [
            SymbolRelationRecord(
                id="rel-1",
                repo_id="repo-1",
                source_symbol_id="sym-1",
                target_raw_name="Session.request",
                relation_type="CALLS",
                resolution_status="heuristic",
                confidence=0.7,
                source_file_id="file-1",
                line_number=25,
            )
        ]
    )

    assert len(store.list_files("repo-1")) == 1
    assert store.delete_repository("repo-1") is True
    assert store.get_repository("repo-1") is None
    assert store.list_files("repo-1") == []


def test_sqlite_store_rejects_unknown_update_fields(tmp_path: Path) -> None:
    store = SQLiteMetadataStore(tmp_path / "test.db")
    store.initialize()
    with pytest.raises(StorageError):
        store.update_repository("repo-1", arbitrary_column="bad")
