"""Security utilities: path traversal protection and GitHub URL validation."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from app.core.exceptions import SecurityViolationError, ValidationError

_GITHUB_SLUG_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")


def validate_github_repo_url(url: str) -> tuple[str, str, str]:
    """Validate and normalize a GitHub repository HTTPS URL.

    Returns:
        Tuple of (normalized_https_url, owner, repo_name).
    """
    cleaned = url.strip()
    if not cleaned:
        raise ValidationError("Repository URL must not be empty.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"https"}:
        raise ValidationError(
            "Only HTTPS GitHub repository URLs are supported.",
            details={"scheme": parsed.scheme},
        )
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        raise ValidationError(
            "Repository host must be github.com.",
            details={"host": parsed.netloc},
        )

    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) < 2:
        raise ValidationError(
            "GitHub URL must include both owner and repository name.",
            details={"path": parsed.path},
        )

    owner = parts[0]
    repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]

    if not _GITHUB_SLUG_PATTERN.match(owner) or not _GITHUB_SLUG_PATTERN.match(repo):
        raise ValidationError(
            "Invalid GitHub owner or repository name.",
            details={"owner": owner, "repo": repo},
        )

    normalized = f"https://github.com/{owner}/{repo}.git"
    return normalized, owner, repo


def safe_resolve_path(base_dir: Path, relative_path: str) -> Path:
    """Resolve a relative path inside base_dir, rejecting any path traversal attempt."""
    if not relative_path or "\x00" in relative_path:
        raise SecurityViolationError("Invalid file path.")

    normalized_rel = relative_path.replace("\\", "/").lstrip("/")
    base_resolved = base_dir.resolve()
    target_resolved = (base_resolved / normalized_rel).resolve()

    try:
        target_resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise SecurityViolationError(
            "Path escapes the allowed repository root.",
            details={"path": relative_path},
        ) from exc

    return target_resolved


def normalize_posix_path(path: Path | str) -> str:
    """Normalize a relative path to forward-slash POSIX format for cross-platform storage."""
    return str(path).replace("\\", "/").lstrip("./")
