"""SQLite implementation of MetadataStore with full schema and cascade support."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.exceptions import StorageError
from app.storage.interfaces import (
    ChatMessageRecord,
    ChatSessionRecord,
    ChunkRecord,
    FileRecord,
    IndexingJobRecord,
    MetadataStore,
    RepositoryRecord,
    SymbolRecord,
    SymbolRelationRecord,
)

_ALLOWED_REPO_UPDATE_FIELDS = frozenset(
    {
        "name",
        "default_branch",
        "selected_branch",
        "local_path",
        "last_indexed_commit_sha",
        "status",
        "embedding_model",
        "embedding_dim",
        "file_count",
        "symbol_count",
        "edge_count",
    }
)

_ALLOWED_JOB_UPDATE_FIELDS = frozenset(
    {
        "status",
        "stage",
        "progress_pct",
        "files_processed",
        "files_total",
        "commit_sha",
        "error_message",
        "started_at",
        "completed_at",
    }
)

_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS repositories (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    default_branch TEXT NOT NULL,
    selected_branch TEXT NOT NULL,
    local_path TEXT,
    last_indexed_commit_sha TEXT,
    status TEXT NOT NULL DEFAULT 'connected',
    embedding_model TEXT,
    embedding_dim INTEGER,
    file_count INTEGER NOT NULL DEFAULT 0,
    symbol_count INTEGER NOT NULL DEFAULT 0,
    edge_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS indexing_jobs (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    stage TEXT NOT NULL DEFAULT 'initializing',
    progress_pct REAL NOT NULL DEFAULT 0.0,
    files_processed INTEGER NOT NULL DEFAULT 0,
    files_total INTEGER NOT NULL DEFAULT 0,
    commit_sha TEXT,
    error_message TEXT,
    started_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    path TEXT NOT NULL,
    language TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    line_count INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    is_config_or_doc INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE (repo_id, path),
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS symbols (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    file_id TEXT NOT NULL,
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    symbol_type TEXT NOT NULL,
    parent_symbol_id TEXT,
    signature TEXT,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    start_byte INTEGER NOT NULL,
    end_byte INTEGER NOT NULL,
    docstring TEXT,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE,
    FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    file_id TEXT NOT NULL,
    symbol_id TEXT,
    parent_chunk_id TEXT,
    chunk_type TEXT NOT NULL,
    content TEXT NOT NULL,
    context_header TEXT,
    content_hash TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    start_byte INTEGER NOT NULL,
    end_byte INTEGER NOT NULL,
    imports_json TEXT NOT NULL DEFAULT '[]',
    references_json TEXT NOT NULL DEFAULT '[]',
    token_estimate INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE,
    FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE,
    FOREIGN KEY (symbol_id) REFERENCES symbols(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS symbol_relations (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    source_symbol_id TEXT NOT NULL,
    target_symbol_id TEXT,
    target_raw_name TEXT,
    relation_type TEXT NOT NULL,
    resolution_status TEXT NOT NULL,
    confidence REAL NOT NULL,
    source_file_id TEXT NOT NULL,
    line_number INTEGER,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE,
    FOREIGN KEY (source_file_id) REFERENCES files(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS embedding_cache (
    content_hash TEXT NOT NULL,
    model_id TEXT NOT NULL,
    dimension INTEGER NOT NULL,
    vector_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (content_hash, model_id)
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    trace_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_files_repo_path ON files(repo_id, path);
CREATE INDEX IF NOT EXISTS idx_symbols_repo_name ON symbols(repo_id, name);
CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_id);
CREATE INDEX IF NOT EXISTS idx_chunks_repo_file ON chunks(repo_id, file_id);
CREATE INDEX IF NOT EXISTS idx_chunks_hash ON chunks(content_hash);
CREATE INDEX IF NOT EXISTS idx_relations_repo_source ON symbol_relations(repo_id, source_symbol_id);
CREATE INDEX IF NOT EXISTS idx_relations_repo_target ON symbol_relations(repo_id, target_symbol_id);
CREATE INDEX IF NOT EXISTS idx_jobs_repo_created ON indexing_jobs(repo_id, created_at DESC);
"""


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class SQLiteMetadataStore(MetadataStore):
    """SQLite-backed relational metadata store using WAL mode and foreign keys."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA busy_timeout = 30000;")
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise StorageError(f"SQLite operation failed: {exc}") from exc
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def health_check(self) -> bool:
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT 1 AS ok").fetchone()
                return bool(row and row["ok"] == 1)
        except StorageError:
            return False

    def create_repository(self, repo: RepositoryRecord) -> RepositoryRecord:
        now = _utc_now()
        created_at = repo.created_at or now
        updated_at = repo.updated_at or now
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO repositories (
                    id, name, url, default_branch, selected_branch, local_path,
                    last_indexed_commit_sha, status, embedding_model, embedding_dim,
                    file_count, symbol_count, edge_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    repo.id,
                    repo.name,
                    repo.url,
                    repo.default_branch,
                    repo.selected_branch,
                    repo.local_path,
                    repo.last_indexed_commit_sha,
                    repo.status,
                    repo.embedding_model,
                    repo.embedding_dim,
                    repo.file_count,
                    repo.symbol_count,
                    repo.edge_count,
                    created_at,
                    updated_at,
                ),
            )
        repo.created_at = created_at
        repo.updated_at = updated_at
        return repo

    def get_repository(self, repo_id: str) -> RepositoryRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM repositories WHERE id = ?",
                (repo_id,),
            ).fetchone()
        return self._row_to_repo(row) if row else None

    def get_repository_by_url(self, url: str) -> RepositoryRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM repositories WHERE url = ?",
                (url,),
            ).fetchone()
        return self._row_to_repo(row) if row else None

    def list_repositories(self) -> list[RepositoryRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM repositories ORDER BY updated_at DESC"
            ).fetchall()
        return [self._row_to_repo(row) for row in rows]

    def update_repository(self, repo_id: str, **fields: Any) -> RepositoryRecord | None:
        invalid = set(fields.keys()) - _ALLOWED_REPO_UPDATE_FIELDS
        if invalid:
            raise StorageError(f"Unsupported repository update fields: {sorted(invalid)}")
        if not fields:
            return self.get_repository(repo_id)

        fields["updated_at"] = _utc_now()
        assignments = ", ".join(f"{col} = ?" for col in fields)
        values = list(fields.values()) + [repo_id]

        with self._connect() as conn:
            conn.execute(f"UPDATE repositories SET {assignments} WHERE id = ?", values)
        return self.get_repository(repo_id)

    def delete_repository(self, repo_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM repositories WHERE id = ?", (repo_id,))
            return cursor.rowcount > 0

    def create_indexing_job(self, job: IndexingJobRecord) -> IndexingJobRecord:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO indexing_jobs (
                    id, repo_id, mode, status, stage, progress_pct,
                    files_processed, files_total, commit_sha, error_message,
                    started_at, completed_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.id,
                    job.repo_id,
                    job.mode,
                    job.status,
                    job.stage,
                    job.progress_pct,
                    job.files_processed,
                    job.files_total,
                    job.commit_sha,
                    job.error_message,
                    job.started_at,
                    job.completed_at,
                    now,
                ),
            )
        return job

    def update_indexing_job(self, job_id: str, **fields: Any) -> IndexingJobRecord | None:
        invalid = set(fields.keys()) - _ALLOWED_JOB_UPDATE_FIELDS
        if invalid:
            raise StorageError(f"Unsupported indexing job update fields: {sorted(invalid)}")
        if fields:
            assignments = ", ".join(f"{col} = ?" for col in fields)
            values = list(fields.values()) + [job_id]
            with self._connect() as conn:
                conn.execute(f"UPDATE indexing_jobs SET {assignments} WHERE id = ?", values)

        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM indexing_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return self._row_to_job(row) if row else None

    def get_latest_indexing_job(self, repo_id: str) -> IndexingJobRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM indexing_jobs
                WHERE repo_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (repo_id,),
            ).fetchone()
        return self._row_to_job(row) if row else None

    def get_indexing_job(self, job_id: str) -> IndexingJobRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM indexing_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
        return self._row_to_job(row) if row else None

    def list_indexing_jobs(self, repo_id: str, limit: int = 20) -> list[IndexingJobRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM indexing_jobs
                WHERE repo_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (repo_id, limit),
            ).fetchall()
        return [self._row_to_job(row) for row in rows]

    def get_symbol(self, symbol_id: str) -> SymbolRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM symbols WHERE id = ?",
                (symbol_id,),
            ).fetchone()
        if row is None:
            return None
        return SymbolRecord(
            id=row["id"],
            repo_id=row["repo_id"],
            file_id=row["file_id"],
            name=row["name"],
            qualified_name=row["qualified_name"],
            symbol_type=row["symbol_type"],
            parent_symbol_id=row["parent_symbol_id"],
            signature=row["signature"],
            start_line=row["start_line"],
            end_line=row["end_line"],
            start_byte=row["start_byte"],
            end_byte=row["end_byte"],
            docstring=row["docstring"],
        )

    def create_chat_session(self, session: ChatSessionRecord) -> ChatSessionRecord:
        now = _utc_now()
        created = session.created_at or now
        updated = session.updated_at or now
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chat_sessions (id, repo_id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session.id, session.repo_id, session.title, created, updated),
            )
        session.created_at = created
        session.updated_at = updated
        return session

    def get_chat_session(self, session_id: str) -> ChatSessionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM chat_sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return ChatSessionRecord(
            id=row["id"],
            repo_id=row["repo_id"],
            title=row["title"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_chat_sessions(self, repo_id: str) -> list[ChatSessionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM chat_sessions
                WHERE repo_id = ?
                ORDER BY updated_at DESC
                """,
                (repo_id,),
            ).fetchall()
        return [
            ChatSessionRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                title=row["title"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def delete_chat_session(self, session_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
            return cursor.rowcount > 0

    def add_chat_message(self, message: ChatMessageRecord) -> ChatMessageRecord:
        now = message.created_at or _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chat_messages (
                    id, session_id, role, content, citations_json, trace_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.id,
                    message.session_id,
                    message.role,
                    message.content,
                    json.dumps(message.citations),
                    json.dumps(message.trace),
                    now,
                ),
            )
            conn.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE id = ?",
                (now, message.session_id),
            )
        message.created_at = now
        return message

    def list_chat_messages(self, session_id: str) -> list[ChatMessageRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM chat_messages
                WHERE session_id = ?
                ORDER BY created_at ASC
                """,
                (session_id,),
            ).fetchall()
        return [
            ChatMessageRecord(
                id=row["id"],
                session_id=row["session_id"],
                role=row["role"],
                content=row["content"],
                citations=json.loads(row["citations_json"]),
                trace=json.loads(row["trace_json"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def upsert_file(self, file_record: FileRecord) -> FileRecord:
        updated_at = file_record.updated_at or _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO files (
                    id, repo_id, path, language, size_bytes, line_count,
                    content_hash, is_config_or_doc, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(repo_id, path) DO UPDATE SET
                    language = excluded.language,
                    size_bytes = excluded.size_bytes,
                    line_count = excluded.line_count,
                    content_hash = excluded.content_hash,
                    is_config_or_doc = excluded.is_config_or_doc,
                    updated_at = excluded.updated_at
                """,
                (
                    file_record.id,
                    file_record.repo_id,
                    file_record.path,
                    file_record.language,
                    file_record.size_bytes,
                    file_record.line_count,
                    file_record.content_hash,
                    int(file_record.is_config_or_doc),
                    updated_at,
                ),
            )
        file_record.updated_at = updated_at
        return file_record

    def list_files(self, repo_id: str) -> list[FileRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM files WHERE repo_id = ? ORDER BY path ASC",
                (repo_id,),
            ).fetchall()
        return [
            FileRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                path=row["path"],
                language=row["language"],
                size_bytes=row["size_bytes"],
                line_count=row["line_count"],
                content_hash=row["content_hash"],
                is_config_or_doc=bool(row["is_config_or_doc"]),
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def delete_file(self, file_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
            return cursor.rowcount > 0

    def delete_file_artifacts(self, file_id: str) -> None:
        """Delete symbols, chunks, and relations associated with a single file before re-parsing."""
        with self._connect() as conn:
            conn.execute("DELETE FROM symbol_relations WHERE source_file_id = ?", (file_id,))
            conn.execute("DELETE FROM chunks WHERE file_id = ?", (file_id,))
            conn.execute("DELETE FROM symbols WHERE file_id = ?", (file_id,))

    def list_symbols(self, repo_id: str, file_id: str | None = None) -> list[SymbolRecord]:
        with self._connect() as conn:
            if file_id is not None:
                rows = conn.execute(
                    "SELECT * FROM symbols WHERE repo_id = ? AND file_id = ? ORDER BY start_line",
                    (repo_id, file_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM symbols WHERE repo_id = ? ORDER BY qualified_name",
                    (repo_id,),
                ).fetchall()
        return [
            SymbolRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                file_id=row["file_id"],
                name=row["name"],
                qualified_name=row["qualified_name"],
                symbol_type=row["symbol_type"],
                parent_symbol_id=row["parent_symbol_id"],
                signature=row["signature"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                start_byte=row["start_byte"],
                end_byte=row["end_byte"],
                docstring=row["docstring"],
            )
            for row in rows
        ]

    def list_chunks(self, repo_id: str, file_id: str | None = None) -> list[ChunkRecord]:
        with self._connect() as conn:
            if file_id is not None:
                rows = conn.execute(
                    "SELECT * FROM chunks WHERE repo_id = ? AND file_id = ? ORDER BY start_line",
                    (repo_id, file_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM chunks WHERE repo_id = ? ORDER BY file_id, start_line",
                    (repo_id,),
                ).fetchall()
        return [
            ChunkRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                file_id=row["file_id"],
                symbol_id=row["symbol_id"],
                parent_chunk_id=row["parent_chunk_id"],
                chunk_type=row["chunk_type"],
                content=row["content"],
                context_header=row["context_header"],
                content_hash=row["content_hash"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                start_byte=row["start_byte"],
                end_byte=row["end_byte"],
                imports=json.loads(row["imports_json"]),
                references=json.loads(row["references_json"]),
                token_estimate=row["token_estimate"],
            )
            for row in rows
        ]

    def insert_symbols(self, symbols: list[SymbolRecord]) -> None:
        if not symbols:
            return
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO symbols (
                    id, repo_id, file_id, name, qualified_name, symbol_type,
                    parent_symbol_id, signature, start_line, end_line,
                    start_byte, end_byte, docstring
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        s.id,
                        s.repo_id,
                        s.file_id,
                        s.name,
                        s.qualified_name,
                        s.symbol_type,
                        s.parent_symbol_id,
                        s.signature,
                        s.start_line,
                        s.end_line,
                        s.start_byte,
                        s.end_byte,
                        s.docstring,
                    )
                    for s in symbols
                ],
            )

    def insert_chunks(self, chunks: list[ChunkRecord]) -> None:
        if not chunks:
            return
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO chunks (
                    id, repo_id, file_id, symbol_id, parent_chunk_id, chunk_type,
                    content, context_header, content_hash, start_line, end_line,
                    start_byte, end_byte, imports_json, references_json, token_estimate
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.id,
                        c.repo_id,
                        c.file_id,
                        c.symbol_id,
                        c.parent_chunk_id,
                        c.chunk_type,
                        c.content,
                        c.context_header,
                        c.content_hash,
                        c.start_line,
                        c.end_line,
                        c.start_byte,
                        c.end_byte,
                        json.dumps(c.imports),
                        json.dumps(c.references),
                        c.token_estimate,
                    )
                    for c in chunks
                ],
            )

    def insert_relations(self, relations: list[SymbolRelationRecord]) -> None:
        if not relations:
            return
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO symbol_relations (
                    id, repo_id, source_symbol_id, target_symbol_id, target_raw_name,
                    relation_type, resolution_status, confidence, source_file_id, line_number
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r.id,
                        r.repo_id,
                        r.source_symbol_id,
                        r.target_symbol_id,
                        r.target_raw_name,
                        r.relation_type,
                        r.resolution_status,
                        r.confidence,
                        r.source_file_id,
                        r.line_number,
                    )
                    for r in relations
                ],
            )

    def delete_repo_relations(self, repo_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM symbol_relations WHERE repo_id = ?", (repo_id,))

    def delete_relations_for_files(self, repo_id: str, file_ids: list[str]) -> None:
        """Delete all outgoing symbol relations originating from the given file_ids."""
        if not file_ids:
            return
        unique_ids = list(dict.fromkeys(file_ids))
        placeholders = ",".join("?" for _ in unique_ids)
        with self._connect() as conn:
            conn.execute(
                f"""
                DELETE FROM symbol_relations
                WHERE repo_id = ? AND source_file_id IN ({placeholders})
                """,
                [repo_id, *unique_ids],
            )

    def delete_orphaned_relations(self, repo_id: str) -> None:
        """Remove relations whose source or target symbol no longer exists."""
        with self._connect() as conn:
            conn.execute(
                """
                DELETE FROM symbol_relations
                WHERE repo_id = ?
                  AND (
                    source_symbol_id NOT IN (SELECT id FROM symbols WHERE repo_id = ?)
                    OR (
                        target_symbol_id IS NOT NULL
                        AND target_symbol_id NOT IN (SELECT id FROM symbols WHERE repo_id = ?)
                    )
                  )
                """,
                (repo_id, repo_id, repo_id),
            )

    def get_reverse_dependent_file_ids(
        self, repo_id: str, target_file_ids: list[str]
    ) -> list[str]:
        """Return distinct file IDs that reference symbols defined in target_file_ids."""
        if not target_file_ids:
            return []
        unique_ids = list(dict.fromkeys(target_file_ids))
        placeholders = ",".join("?" for _ in unique_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT DISTINCT source_file_id
                FROM symbol_relations
                WHERE repo_id = ?
                  AND target_symbol_id IN (
                      SELECT id FROM symbols
                      WHERE repo_id = ? AND file_id IN ({placeholders})
                  )
                  AND source_file_id NOT IN ({placeholders})
                """,
                [repo_id, repo_id, *unique_ids, *unique_ids],
            ).fetchall()
        return [str(row["source_file_id"]) for row in rows]

    def list_relations(self, repo_id: str) -> list[SymbolRelationRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM symbol_relations WHERE repo_id = ?",
                (repo_id,),
            ).fetchall()
        return [
            SymbolRelationRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                source_symbol_id=row["source_symbol_id"],
                target_symbol_id=row["target_symbol_id"],
                target_raw_name=row["target_raw_name"],
                relation_type=row["relation_type"],
                resolution_status=row["resolution_status"],
                confidence=float(row["confidence"]),
                source_file_id=row["source_file_id"],
                line_number=row["line_number"],
            )
            for row in rows
        ]

    def get_chunks_by_ids(self, chunk_ids: list[str]) -> dict[str, ChunkRecord]:
        if not chunk_ids:
            return {}
        unique_ids = list(dict.fromkeys(chunk_ids))
        placeholders = ",".join("?" for _ in unique_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM chunks WHERE id IN ({placeholders})",
                unique_ids,
            ).fetchall()
        result: dict[str, ChunkRecord] = {}
        for row in rows:
            result[row["id"]] = ChunkRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                file_id=row["file_id"],
                symbol_id=row["symbol_id"],
                parent_chunk_id=row["parent_chunk_id"],
                chunk_type=row["chunk_type"],
                content=row["content"],
                context_header=row["context_header"],
                content_hash=row["content_hash"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                start_byte=row["start_byte"],
                end_byte=row["end_byte"],
                imports=json.loads(row["imports_json"]),
                references=json.loads(row["references_json"]),
                token_estimate=row["token_estimate"],
            )
        return result

    def get_files_by_ids(self, file_ids: list[str]) -> dict[str, FileRecord]:
        if not file_ids:
            return {}
        unique_ids = list(dict.fromkeys(file_ids))
        placeholders = ",".join("?" for _ in unique_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM files WHERE id IN ({placeholders})",
                unique_ids,
            ).fetchall()
        return {
            row["id"]: FileRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                path=row["path"],
                language=row["language"],
                size_bytes=row["size_bytes"],
                line_count=row["line_count"],
                content_hash=row["content_hash"],
                is_config_or_doc=bool(row["is_config_or_doc"]),
                updated_at=row["updated_at"],
            )
            for row in rows
        }

    def get_symbols_by_ids(self, symbol_ids: list[str]) -> dict[str, SymbolRecord]:
        if not symbol_ids:
            return {}
        unique_ids = list(dict.fromkeys(symbol_ids))
        placeholders = ",".join("?" for _ in unique_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM symbols WHERE id IN ({placeholders})",
                unique_ids,
            ).fetchall()
        return {
            row["id"]: SymbolRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                file_id=row["file_id"],
                name=row["name"],
                qualified_name=row["qualified_name"],
                symbol_type=row["symbol_type"],
                parent_symbol_id=row["parent_symbol_id"],
                signature=row["signature"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                start_byte=row["start_byte"],
                end_byte=row["end_byte"],
                docstring=row["docstring"],
            )
            for row in rows
        }

    def search_symbols(self, repo_id: str, query: str, limit: int = 20) -> list[SymbolRecord]:
        pattern = f"%{query.strip()}%"
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM symbols
                WHERE repo_id = ?
                  AND (name LIKE ? OR qualified_name LIKE ?)
                ORDER BY
                    CASE WHEN LOWER(name) = LOWER(?) THEN 0 ELSE 1 END,
                    LENGTH(qualified_name) ASC
                LIMIT ?
                """,
                (repo_id, pattern, pattern, query.strip(), limit),
            ).fetchall()
        return [
            SymbolRecord(
                id=row["id"],
                repo_id=row["repo_id"],
                file_id=row["file_id"],
                name=row["name"],
                qualified_name=row["qualified_name"],
                symbol_type=row["symbol_type"],
                parent_symbol_id=row["parent_symbol_id"],
                signature=row["signature"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                start_byte=row["start_byte"],
                end_byte=row["end_byte"],
                docstring=row["docstring"],
            )
            for row in rows
        ]

    def get_cached_embeddings(
        self, content_hashes: list[str], model_id: str
    ) -> dict[str, list[float]]:
        if not content_hashes:
            return {}
        unique_hashes = list(dict.fromkeys(content_hashes))
        placeholders = ",".join("?" for _ in unique_hashes)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT content_hash, vector_json
                FROM embedding_cache
                WHERE model_id = ? AND content_hash IN ({placeholders})
                """,
                [model_id, *unique_hashes],
            ).fetchall()
        return {row["content_hash"]: json.loads(row["vector_json"]) for row in rows}

    def save_cached_embeddings(
        self, model_id: str, vectors_by_hash: dict[str, list[float]]
    ) -> None:
        if not vectors_by_hash:
            return
        now = _utc_now()
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO embedding_cache (
                    content_hash, model_id, dimension, vector_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (chash, model_id, len(vec), json.dumps(vec), now)
                    for chash, vec in vectors_by_hash.items()
                ],
            )

    @staticmethod
    def _row_to_repo(row: sqlite3.Row) -> RepositoryRecord:
        return RepositoryRecord(
            id=row["id"],
            name=row["name"],
            url=row["url"],
            default_branch=row["default_branch"],
            selected_branch=row["selected_branch"],
            local_path=row["local_path"],
            last_indexed_commit_sha=row["last_indexed_commit_sha"],
            status=row["status"],
            embedding_model=row["embedding_model"],
            embedding_dim=row["embedding_dim"],
            file_count=row["file_count"],
            symbol_count=row["symbol_count"],
            edge_count=row["edge_count"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> IndexingJobRecord:
        return IndexingJobRecord(
            id=row["id"],
            repo_id=row["repo_id"],
            mode=row["mode"],
            status=row["status"],
            stage=row["stage"],
            progress_pct=row["progress_pct"],
            files_processed=row["files_processed"],
            files_total=row["files_total"],
            commit_sha=row["commit_sha"],
            error_message=row["error_message"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )
