"""Repository ingestion service: GitHub metadata, Git clone, file filtering, and SQLite."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

from app.config.settings import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.ingestion.file_filter import DiscoveredFile, FileFilter
from app.ingestion.git_manager import GitManager
from app.ingestion.github_client import GitHubClient
from app.storage.interfaces import FileRecord, RepositoryRecord
from app.storage.sqlite_store import SQLiteMetadataStore

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class IngestionSummary:
    repo_id: str
    branch: str
    commit_sha: str
    local_path: str
    discovered_files: list[DiscoveredFile] = field(default_factory=list)
    persisted_file_count: int = 0
    skipped_counts: dict[str, int] = field(default_factory=dict)
    language_breakdown: dict[str, int] = field(default_factory=dict)


class IngestionService:
    """Coordinates repository connection, cloning, file filtering, and metadata storage."""

    def __init__(
        self,
        settings: Settings,
        metadata_store: SQLiteMetadataStore,
        github_client: GitHubClient | None = None,
        git_manager: GitManager | None = None,
        file_filter: FileFilter | None = None,
    ) -> None:
        self.settings = settings
        self.metadata_store = metadata_store
        self.github_client = github_client or GitHubClient(
            github_token=settings.github_token,
        )
        self.git_manager = git_manager or GitManager(
            repos_dir=settings.repos_dir,
            max_repo_size_mb=settings.max_repo_size_mb,
            github_token=settings.github_token,
        )
        self.file_filter = file_filter or FileFilter(
            max_file_size_kb=settings.max_file_size_kb,
            max_files_per_repo=settings.max_files_per_repo,
        )

    def list_remote_branches(self, repo_url: str) -> list[str]:
        """Return remote branch names for a GitHub repository URL."""
        return self.github_client.list_branches(repo_url)

    def connect_repository(
        self,
        repo_url: str,
        selected_branch: str | None = None,
    ) -> RepositoryRecord:
        """Validate a GitHub repository via API and persist its metadata record."""
        info = self.github_client.get_repository_info(
            repo_url,
            max_repo_size_mb=self.settings.max_repo_size_mb,
        )

        existing = self.metadata_store.get_repository_by_url(info.clone_url)
        if existing is not None:
            raise ConflictError(
                f"Repository '{info.full_name}' is already connected.",
                details={"repo_id": existing.id, "url": existing.url},
            )

        branch = (selected_branch or info.default_branch).strip() or info.default_branch
        record = RepositoryRecord(
            id=str(uuid.uuid4()),
            name=info.full_name,
            url=info.clone_url,
            default_branch=info.default_branch,
            selected_branch=branch,
            status="connected",
        )
        return self.metadata_store.create_repository(record)

    def select_branch(self, repo_id: str, branch: str) -> RepositoryRecord:
        """Update the selected branch for a connected repository."""
        repo = self.metadata_store.get_repository(repo_id)
        if repo is None:
            raise NotFoundError(f"Repository '{repo_id}' not found.")
        updated = self.metadata_store.update_repository(
            repo_id,
            selected_branch=branch.strip(),
        )
        assert updated is not None
        return updated

    def ingest_repository(
        self,
        repo_id: str,
        clone_url_override: str | None = None,
    ) -> IngestionSummary:
        """Clone/update a connected repository, filter its files, and store metadata in SQLite."""
        repo = self.metadata_store.get_repository(repo_id)
        if repo is None:
            raise NotFoundError(f"Repository '{repo_id}' not found.")

        self.metadata_store.update_repository(repo_id, status="ingesting")
        try:
            clone_url = clone_url_override or repo.url
            clone_result = self.git_manager.clone_or_update(
                repo_id=repo.id,
                clone_url=clone_url,
                branch=repo.selected_branch,
            )

            discovery = self.file_filter.discover_files(clone_result.local_path)

            existing_files = {f.path: f for f in self.metadata_store.list_files(repo.id)}
            discovered_paths: set[str] = set()
            language_breakdown: dict[str, int] = {}

            for item in discovery.accepted:
                discovered_paths.add(item.relative_path)
                language_breakdown[item.language] = language_breakdown.get(item.language, 0) + 1
                existing = existing_files.get(item.relative_path)
                file_id = existing.id if existing else str(uuid.uuid4())
                self.metadata_store.upsert_file(
                    FileRecord(
                        id=file_id,
                        repo_id=repo.id,
                        path=item.relative_path,
                        language=item.language,
                        size_bytes=item.size_bytes,
                        line_count=item.line_count,
                        content_hash=item.content_hash,
                        is_config_or_doc=item.is_config_or_doc,
                    )
                )

            # Remove files that no longer exist in the repository
            for old_path, old_file in existing_files.items():
                if old_path not in discovered_paths:
                    self.metadata_store.delete_file(old_file.id)

            self.metadata_store.update_repository(
                repo.id,
                local_path=str(clone_result.local_path),
                last_indexed_commit_sha=clone_result.commit_sha,
                file_count=len(discovery.accepted),
                status="ingested",
            )

            logger.info(
                "Ingested repository %s (%s @ %s): %d files kept",
                repo.name,
                clone_result.branch,
                clone_result.commit_sha[:8],
                len(discovery.accepted),
            )

            return IngestionSummary(
                repo_id=repo.id,
                branch=clone_result.branch,
                commit_sha=clone_result.commit_sha,
                local_path=str(clone_result.local_path),
                discovered_files=discovery.accepted,
                persisted_file_count=len(discovery.accepted),
                skipped_counts=discovery.skipped_counts,
                language_breakdown=language_breakdown,
            )
        except Exception:
            self.metadata_store.update_repository(repo_id, status="error")
            raise

    def delete_repository(self, repo_id: str) -> bool:
        """Delete repository metadata from SQLite and clean up its local clone directory."""
        deleted = self.metadata_store.delete_repository(repo_id)
        self.git_manager.cleanup_repository(repo_id)
        return deleted
