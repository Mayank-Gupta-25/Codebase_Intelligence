"""Unit tests for GitHub URL validation and path traversal protection."""

from pathlib import Path

import pytest

from app.core.exceptions import SecurityViolationError, ValidationError
from app.core.security import normalize_posix_path, safe_resolve_path, validate_github_repo_url


def test_validate_github_repo_url_normalizes_https() -> None:
    url, owner, repo = validate_github_repo_url("https://github.com/psf/requests")
    assert url == "https://github.com/psf/requests.git"
    assert owner == "psf"
    assert repo == "requests"

    url2, owner2, repo2 = validate_github_repo_url("https://github.com/colinhacks/zod.git")
    assert url2 == "https://github.com/colinhacks/zod.git"
    assert owner2 == "colinhacks"
    assert repo2 == "zod"


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "http://github.com/psf/requests",
        "https://gitlab.com/psf/requests",
        "https://github.com/only-owner",
        "file:///etc/passwd",
    ],
)
def test_validate_github_repo_url_rejects_invalid_inputs(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        validate_github_repo_url(bad_url)


def test_safe_resolve_path_blocks_traversal(tmp_path: Path) -> None:
    nested = tmp_path / "src" / "main.py"
    nested.parent.mkdir(parents=True)
    nested.write_text("print('ok')", encoding="utf-8")

    resolved = safe_resolve_path(tmp_path, "src/main.py")
    assert resolved == nested.resolve()

    with pytest.raises(SecurityViolationError):
        safe_resolve_path(tmp_path, "../outside.txt")

    with pytest.raises(SecurityViolationError):
        safe_resolve_path(tmp_path, "src/../../outside.txt")


def test_normalize_posix_path_handles_windows_separators() -> None:
    assert normalize_posix_path(r"src\api\health.py") == "src/api/health.py"
