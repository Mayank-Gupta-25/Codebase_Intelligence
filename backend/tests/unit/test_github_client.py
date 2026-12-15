"""Unit tests for GitHubClient using httpx.MockTransport (no live network)."""

import httpx
import pytest

from app.core.exceptions import IngestionError, NotFoundError, ValidationError
from app.ingestion.github_client import GitHubClient


def _make_mock_transport(handlers: dict[str, tuple[int, object]]) -> httpx.MockTransport:
    def _handler(request: httpx.Request) -> httpx.Response:
        key = request.url.path
        if key in handlers:
            status_code, payload = handlers[key]
            return httpx.Response(status_code=status_code, json=payload)
        return httpx.Response(status_code=404, json={"message": "Not Found"})

    return httpx.MockTransport(_handler)


def test_get_repository_info_and_list_branches() -> None:
    transport = _make_mock_transport(
        {
            "/repos/psf/requests": (
                200,
                {
                    "full_name": "psf/requests",
                    "default_branch": "main",
                    "private": False,
                    "size": 4500,
                    "description": "A simple, yet elegant, HTTP library.",
                },
            ),
            "/repos/psf/requests/branches": (
                200,
                [{"name": "main"}, {"name": "release/2.32"}],
            ),
        }
    )

    client = GitHubClient(transport=transport)
    info = client.get_repository_info("https://github.com/psf/requests", max_repo_size_mb=250)
    assert info.owner == "psf"
    assert info.name == "requests"
    assert info.full_name == "psf/requests"
    assert info.default_branch == "main"
    assert info.clone_url == "https://github.com/psf/requests.git"
    assert info.size_kb == 4500

    branches = client.list_branches("https://github.com/psf/requests")
    assert branches == ["main", "release/2.32"]


def test_get_repository_info_enforces_size_limit() -> None:
    transport = _make_mock_transport(
        {
            "/repos/org/huge": (
                200,
                {
                    "full_name": "org/huge",
                    "default_branch": "main",
                    "private": False,
                    "size": 300 * 1024,  # 300 MB
                },
            )
        }
    )
    client = GitHubClient(transport=transport)
    with pytest.raises(ValidationError):
        client.get_repository_info("https://github.com/org/huge", max_repo_size_mb=250)


def test_get_repository_info_handles_404_and_rate_limit() -> None:
    transport = _make_mock_transport(
        {
            "/repos/org/missing": (404, {"message": "Not Found"}),
            "/repos/org/limited": (403, {"message": "API rate limit exceeded"}),
        }
    )
    client = GitHubClient(transport=transport)

    with pytest.raises(NotFoundError):
        client.get_repository_info("https://github.com/org/missing")

    with pytest.raises(IngestionError):
        client.get_repository_info("https://github.com/org/limited")
