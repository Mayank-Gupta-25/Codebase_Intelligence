"""GitHub REST API client for repository validation, metadata, and branch listing."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from app.core.exceptions import IngestionError, NotFoundError, ValidationError
from app.core.security import validate_github_repo_url

logger = logging.getLogger(__name__)

_GITHUB_API_BASE = "https://api.github.com"


@dataclass(slots=True)
class GitHubRepoInfo:
    owner: str
    name: str
    full_name: str
    clone_url: str
    default_branch: str
    private: bool
    size_kb: int
    description: str | None = None


class GitHubClient:
    """Async/sync-friendly GitHub REST API wrapper with optional PAT authentication."""

    def __init__(
        self,
        github_token: str | None = None,
        timeout_seconds: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._token = github_token
        self._timeout = timeout_seconds
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Codebase-Intelligence-Platform/0.1",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _make_client(self) -> httpx.Client:
        return httpx.Client(
            base_url=_GITHUB_API_BASE,
            headers=self._headers(),
            timeout=self._timeout,
            transport=self._transport,
        )

    def get_repository_info(
        self, repo_url: str, max_repo_size_mb: int | None = None
    ) -> GitHubRepoInfo:
        """Validate a GitHub URL and fetch repository metadata from the GitHub API."""
        normalized_url, owner, repo = validate_github_repo_url(repo_url)

        try:
            with self._make_client() as client:
                response = client.get(f"/repos/{owner}/{repo}")
        except httpx.HTTPError as exc:
            raise IngestionError(
                f"Failed to reach GitHub API for {owner}/{repo}: {exc}"
            ) from exc

        if response.status_code == 404:
            raise NotFoundError(
                f"GitHub repository '{owner}/{repo}' was not found or requires a GITHUB_TOKEN.",
                details={"owner": owner, "repo": repo},
            )
        if response.status_code in {401, 403}:
            raise IngestionError(
                f"GitHub API access denied or rate-limited (HTTP {response.status_code}). "
                "Configure GITHUB_TOKEN in .env for private repositories or higher rate limits.",
                details={"status_code": response.status_code},
            )
        if response.status_code >= 400:
            raise IngestionError(
                f"GitHub API returned HTTP {response.status_code} for {owner}/{repo}.",
                details={"status_code": response.status_code},
            )

        data = response.json()
        size_kb = int(data.get("size", 0))

        if max_repo_size_mb is not None and size_kb > max_repo_size_mb * 1024:
            raise ValidationError(
                f"Repository '{owner}/{repo}' ({size_kb / 1024:.1f} MB) exceeds the configured "
                f"limit of {max_repo_size_mb} MB.",
                details={"size_kb": size_kb, "max_repo_size_mb": max_repo_size_mb},
            )

        return GitHubRepoInfo(
            owner=owner,
            name=repo,
            full_name=str(data.get("full_name") or f"{owner}/{repo}"),
            clone_url=normalized_url,
            default_branch=str(data.get("default_branch") or "main"),
            private=bool(data.get("private", False)),
            size_kb=size_kb,
            description=data.get("description"),
        )

    def list_branches(self, repo_url: str, per_page: int = 100) -> list[str]:
        """List branch names for a GitHub repository."""
        _, owner, repo = validate_github_repo_url(repo_url)

        try:
            with self._make_client() as client:
                response = client.get(
                    f"/repos/{owner}/{repo}/branches",
                    params={"per_page": min(max(per_page, 1), 100)},
                )
        except httpx.HTTPError as exc:
            raise IngestionError(
                f"Failed to list branches for {owner}/{repo}: {exc}"
            ) from exc

        if response.status_code == 404:
            raise NotFoundError(
                f"GitHub repository '{owner}/{repo}' was not found.",
                details={"owner": owner, "repo": repo},
            )
        if response.status_code in {401, 403}:
            raise IngestionError(
                f"GitHub API denied branch listing (HTTP {response.status_code}).",
                details={"status_code": response.status_code},
            )
        if response.status_code >= 400:
            raise IngestionError(
                f"GitHub API returned HTTP {response.status_code} listing branches.",
                details={"status_code": response.status_code},
            )

        payload = response.json()
        return [
            str(branch["name"])
            for branch in payload
            if isinstance(branch, dict) and "name" in branch
        ]
