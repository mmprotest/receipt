"""Shared real-Git fixtures."""

from pathlib import Path

import pytest

from tests.git_support import GitRepository, create_git_repository


@pytest.fixture
def git_repo(tmp_path: Path) -> GitRepository:
    return create_git_repository(tmp_path / "repository with spaces ü")
