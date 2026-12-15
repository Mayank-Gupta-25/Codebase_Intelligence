"""Offline unit tests for GitManager using a real local Git repository in tmp_path."""

from pathlib import Path

from git import Repo

from app.ingestion.git_manager import GitManager


def _create_sample_git_repo(repo_dir: Path) -> tuple[str, str]:
    """Create a local git repo with 'main' and 'feature' branches and return their commit SHAs."""
    repo = Repo.init(repo_dir, initial_branch="main")
    try:
        with repo.config_writer() as cw:
            cw.set_value("user", "name", "Test User")
            cw.set_value("user", "email", "test@example.com")

        (repo_dir / "main.py").write_text("print('main')\n", encoding="utf-8")
        repo.index.add(["main.py"])
        main_commit = repo.index.commit("Initial commit on main").hexsha

        repo.git.checkout("-b", "feature")
        (repo_dir / "feature.py").write_text("print('feature')\n", encoding="utf-8")
        repo.index.add(["feature.py"])
        feature_commit = repo.index.commit("Add feature file").hexsha

        repo.git.checkout("main")
        return main_commit, feature_commit
    finally:
        repo.close()


def test_git_manager_clone_branch_update_and_cleanup(tmp_path: Path) -> None:
    origin_dir = tmp_path / "origin_repo"
    origin_dir.mkdir()
    main_sha, feature_sha = _create_sample_git_repo(origin_dir)

    clones_dir = tmp_path / "clones"
    manager = GitManager(repos_dir=clones_dir, max_repo_size_mb=50)

    # Clone main branch
    result = manager.clone_or_update(
        repo_id="repo-1",
        clone_url=str(origin_dir),
        branch="main",
    )
    assert result.commit_sha == main_sha
    assert (result.local_path / "main.py").is_file()
    assert not (result.local_path / "feature.py").exists()

    # Switch & update to feature branch on existing clone
    updated = manager.clone_or_update(
        repo_id="repo-1",
        clone_url=str(origin_dir),
        branch="feature",
    )
    assert updated.commit_sha == feature_sha
    assert (updated.local_path / "feature.py").is_file()

    # Cleanup removes local clone cleanly (including Windows read-only .git files)
    manager.cleanup_repository("repo-1")
    assert not (clones_dir / "repo-1").exists()
