"""Repository ingestion, GitHub metadata, and file filtering subsystem."""

from app.ingestion.file_filter import (
    DiscoveredFile,
    FileDiscoveryResult,
    FileFilter,
    LanguageRegistry,
    is_binary_file,
    is_generated_file,
)
from app.ingestion.git_manager import CloneResult, GitManager, safe_rmtree
from app.ingestion.github_client import GitHubClient, GitHubRepoInfo
from app.ingestion.service import IngestionService, IngestionSummary

__all__ = [
    "CloneResult",
    "DiscoveredFile",
    "FileDiscoveryResult",
    "FileFilter",
    "GitHubClient",
    "GitHubRepoInfo",
    "GitManager",
    "IngestionService",
    "IngestionSummary",
    "LanguageRegistry",
    "is_binary_file",
    "is_generated_file",
    "safe_rmtree",
]
