"""Helpers for integration tests backed by real temporary Git repositories."""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from receipt.git_state import resolve_git_executable

_COMMIT_ENVIRONMENT = {
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00+00:00",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00+00:00",
}


@dataclass(frozen=True)
class GitRepository:
    """Small test facade that always invokes the real Git executable."""

    path: Path
    executable: Path

    def git(
        self,
        *arguments: str,
        input_bytes: bytes | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        environment = os.environ.copy()
        environment.update(_COMMIT_ENVIRONMENT)
        completed = subprocess.run(
            [str(self.executable), *arguments],
            cwd=self.path,
            input=input_bytes,
            capture_output=True,
            check=False,
            shell=False,
            env=environment,
        )
        if check and completed.returncode != 0:
            raise AssertionError(
                f"Git command failed ({completed.returncode}): "
                f"{completed.stderr.decode(errors='replace')}"
            )
        return completed

    def write_bytes(self, relative_path: str, content: bytes) -> Path:
        path = self.path.joinpath(*relative_path.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def write_text(self, relative_path: str, content: str) -> Path:
        return self.write_bytes(relative_path, content.encode("utf-8"))

    def commit_all(self, message: str) -> str:
        self.git("add", "--all")
        self.git("commit", "-m", message)
        return self.git("rev-parse", "HEAD").stdout.decode("ascii").strip()


def create_git_repository(path: Path) -> GitRepository:
    """Create a deterministic one-commit repository for inspection tests."""
    path.mkdir(parents=True)
    repository = GitRepository(path=path, executable=resolve_git_executable())
    repository.git("init", "-b", "main")
    repository.git("config", "user.name", "Receipt Tests")
    repository.git("config", "user.email", "receipt-tests@example.invalid")
    repository.git("config", "commit.gpgSign", "false")
    repository.git("config", "core.autocrlf", "false")
    repository.git("config", "core.fileMode", "true")
    repository.git("config", "core.symlinks", "true")
    repository.git("config", "status.renames", "copies")
    repository.write_bytes("tracked.txt", b"alpha\nbeta\n")
    repository.commit_all("initial")
    return repository


__all__ = ["GitRepository", "create_git_repository"]
