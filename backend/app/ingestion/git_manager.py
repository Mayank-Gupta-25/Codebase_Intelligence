"""Programmatic Git repository cloning, branch checkout, metadata, and safe cleanup."""

from __future__ import annotations

import logging
import os
import shutil
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

from git import GitCommandError, InvalidGitRepositoryError, NoSuchPathError, Repo

from app.core.exceptions import IngestionError, ValidationError

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class CloneResult:
    local_path: Path
    branch: str
    commit_sha: str
    size_bytes: int


def _handle_remove_readonly(func: Callable[..., Any], path: str, _exc: BaseException) -> None:
    """Windows-safe rmtree error handler that clears read-only bits on .git pack files."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError as err:
        logger.warning("Failed to remove path during cleanup %s: %s", path, err)


def safe_rmtree(target: Path) -> None:
    """Safely delete a directory tree, including read-only .git files on Windows."""
    if not target.exists():
        return
    shutil.rmtree(target, onexc=_handle_remove_readonly)


def compute_directory_size_bytes(root: Path, exclude_git_dir: bool = True) -> int:
    """Compute total size in bytes of files under root."""
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        if exclude_git_dir and ".git" in dirnames:
            dirnames.remove(".git")
        for filename in filenames:
            file_path = Path(dirpath) / filename
            try:
                if not file_path.is_symlink():
                    total += file_path.stat().st_size
            except OSError:
                continue
    return total


class GitManager:
    """Manages local Git clones, branch checkouts, fetches, and cleanup."""

    def __init__(
        self,
        repos_dir: Path,
        max_repo_size_mb: int = 250,
        github_token: str | None = None,
    ) -> None:
        self.repos_dir = Path(repos_dir)
        self.max_repo_size_mb = max_repo_size_mb
        self._github_token = github_token

    def _inject_token_for_clone(self, clone_url: str) -> str:
        """Inject GitHub token into HTTPS URL transiently for cloning (never logged/persisted)."""
        if not self._github_token:
            return clone_url
        parsed = urlparse(clone_url)
        if parsed.scheme == "https" and parsed.netloc.lower() in {"github.com", "www.github.com"}:
            netloc = f"x-access-token:{self._github_token}@{parsed.netloc}"
            return urlunparse(parsed._replace(netloc=netloc))
        return clone_url

    def _strip_credentials_from_remote(self, repo: Repo, clean_url: str) -> None:
        """Ensure the persisted .git/config remote URL never stores an access token."""
        try:
            if "origin" in repo.remotes:
                repo.remotes.origin.set_url(clean_url)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Unable to sanitize origin remote URL: %s", exc)

    def clone_or_update(
        self,
        repo_id: str,
        clone_url: str,
        branch: str,
        shallow: bool = False,
    ) -> CloneResult:
        """Clone a repository (or fetch & checkout if already cloned) and verify size limits."""
        self.repos_dir.mkdir(parents=True, exist_ok=True)
        target_dir = (self.repos_dir / repo_id).resolve()

        try:
            target_dir.relative_to(self.repos_dir.resolve())
        except ValueError as exc:
            raise ValidationError("Invalid repository ID for local storage path.") from exc

        auth_url = self._inject_token_for_clone(clone_url)

        try:
            if target_dir.exists() and (target_dir / ".git").exists():
                repo = self._update_existing(target_dir, auth_url, clone_url, branch)
            else:
                if target_dir.exists():
                    safe_rmtree(target_dir)
                kwargs: dict[str, Any] = {"branch": branch}
                if shallow:
                    kwargs["depth"] = 1
                repo = Repo.clone_from(auth_url, target_dir, **kwargs)
                self._strip_credentials_from_remote(repo, clone_url)
        except GitCommandError as exc:
            safe_rmtree(target_dir)
            raise IngestionError(
                f"Git clone/update failed for branch '{branch}'. "
                "Verify the repository URL and branch name.",
                details={"branch": branch, "stderr": str(exc.stderr).strip()[:400]},
            ) from exc
        except (InvalidGitRepositoryError, NoSuchPathError, OSError) as exc:
            safe_rmtree(target_dir)
            raise IngestionError(f"Failed to prepare local repository: {exc}") from exc

        try:
            size_bytes = compute_directory_size_bytes(target_dir, exclude_git_dir=True)
            max_bytes = self.max_repo_size_mb * 1024 * 1024
            if size_bytes > max_bytes:
                repo.close()
                safe_rmtree(target_dir)
                raise ValidationError(
                    f"Cloned repository working tree ({size_bytes / (1024 * 1024):.1f} MB) "
                    f"exceeds limit of {self.max_repo_size_mb} MB.",
                    details={"size_bytes": size_bytes, "max_repo_size_mb": self.max_repo_size_mb},
                )

            commit_sha = repo.head.commit.hexsha
            active_branch = branch
            return CloneResult(
                local_path=target_dir,
                branch=active_branch,
                commit_sha=commit_sha,
                size_bytes=size_bytes,
            )
        finally:
            repo.close()

    def _update_existing(
        self, target_dir: Path, auth_url: str, clean_url: str, branch: str
    ) -> Repo:
        repo = Repo(target_dir)
        try:
            origin = repo.remotes.origin
            origin.set_url(auth_url)
            try:
                origin.fetch(prune=True)
                if branch in [head.name for head in repo.heads]:
                    repo.git.checkout(branch)
                    repo.git.reset("--hard", f"origin/{branch}")
                else:
                    repo.git.checkout("-b", branch, f"origin/{branch}")
            finally:
                self._strip_credentials_from_remote(repo, clean_url)
            return repo
        except Exception:
            repo.close()
            raise

    def get_head_commit(self, local_path: Path) -> str:
        """Return the current HEAD commit SHA of a cloned repository."""
        repo = Repo(local_path)
        try:
            return repo.head.commit.hexsha
        finally:
            repo.close()

    def cleanup_repository(self, repo_id: str) -> None:
        """Safely remove a repository's local clone directory."""
        target_dir = (self.repos_dir / repo_id).resolve()
        try:
            target_dir.relative_to(self.repos_dir.resolve())
        except ValueError as exc:
            raise ValidationError("Invalid repository ID for cleanup.") from exc
        safe_rmtree(target_dir)
