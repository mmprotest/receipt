"""Typed exception vocabulary for Receipt."""

from pathlib import Path


class ReceiptError(Exception):
    """Base class for errors that will become public ``ERROR`` verdicts."""


class CommandConfigurationError(ReceiptError):
    """Raised when flags or ``.receipt.toml`` cannot define one safe check."""


class MissingCommandError(CommandConfigurationError):
    """Raised when neither CLI flags nor configuration declare a check."""


class CommandRunnerError(ReceiptError):
    """Raised when command output cannot be captured reliably."""


class StorageError(ReceiptError):
    """Base class for repository-local Receipt storage failures."""


class StorageSafetyError(StorageError):
    """Raised when a storage path is unsafe, redirected, or the wrong type."""


class StorageLockError(StorageError):
    """Raised when another Receipt mutation holds the repository lock."""


class StorageCleanupError(StorageError):
    """Raised when an exact cleanup scope cannot be planned or completed safely."""


class ActiveSessionExistsError(StorageError):
    """Raised when start would overwrite an active session without replacement."""


class ActiveSessionReadError(StorageError):
    """Raised when an existing active session cannot be read safely."""


class ReceiptReadError(StorageError):
    """Raised when a final receipt or its required evidence is invalid."""


class AtomicWriteError(StorageError):
    """Raised when staged evidence or active state cannot be committed atomically."""


class BaselineStateChangedError(ReceiptError):
    """Raised when repository state changes between preview and execution."""


class GitStateError(ReceiptError):
    """Base class for read-only Git-state inspection failures."""


class GitExecutableNotFoundError(GitStateError):
    """Raised when the requested Git executable cannot be resolved."""

    def __init__(self, requested: str) -> None:
        self.requested = requested
        super().__init__(f"Git executable was not found: {requested}")


class RepositoryPathError(GitStateError):
    """Raised when a requested inspection path is missing or unusable."""

    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__(f"Repository inspection path is unavailable: {path}")


class NotGitRepositoryError(GitStateError):
    """Raised when a path is not inside a Git working tree."""

    def __init__(self, path: Path) -> None:
        self.path = path
        super().__init__(f"Not inside a Git working tree: {path}")


class UnbornHeadError(GitStateError):
    """Raised when a repository has no commit to bind as its base SHA."""

    def __init__(self, repository_root: Path) -> None:
        self.repository_root = repository_root
        super().__init__("The Git repository has no HEAD commit.")


class GitCommandError(GitStateError):
    """Raised when a read-only Git command fails."""

    def __init__(
        self,
        command: tuple[str, ...],
        returncode: int,
        stderr: bytes,
    ) -> None:
        self.command = command
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(f"Git command failed with exit code {returncode}.")


class GitCommandTimeoutError(GitStateError):
    """Raised when a read-only Git command exceeds its bounded timeout."""

    def __init__(self, command: tuple[str, ...], timeout_seconds: float) -> None:
        self.command = command
        self.timeout_seconds = timeout_seconds
        super().__init__(f"Git command exceeded {timeout_seconds:g} seconds.")


class MalformedGitOutputError(GitStateError):
    """Raised when stable Git plumbing output cannot be parsed safely."""


class UnsafeGitConfigurationError(GitStateError):
    """Raised when Git configuration cannot be neutralised safely."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"Git filter configuration cannot be disabled safely: {key!r}")


class UnsafeRepositoryPathError(GitStateError):
    """Raised when a repository-relative path could escape safe inspection."""

    def __init__(self, path: str, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"Unsafe repository path {path!r}: {reason}")


class UntrackedFileTooLargeError(GitStateError):
    """Raised instead of silently omitting an oversized untracked file."""

    def __init__(self, path: str, size_bytes: int, limit_bytes: int) -> None:
        self.path = path
        self.size_bytes = size_bytes
        self.limit_bytes = limit_bytes
        super().__init__(
            f"Untracked file {path!r} is {size_bytes} bytes; "
            f"the limit is {limit_bytes} bytes."
        )


class UntrackedTotalTooLargeError(GitStateError):
    """Raised when total untracked content exceeds the inspection limit."""

    def __init__(self, size_bytes: int, limit_bytes: int) -> None:
        self.size_bytes = size_bytes
        self.limit_bytes = limit_bytes
        super().__init__(
            f"Untracked content is at least {size_bytes} bytes; "
            f"the total limit is {limit_bytes} bytes."
        )


class UntrackedFileReadError(GitStateError):
    """Raised when required untracked content cannot be read consistently."""

    def __init__(self, path: str, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"Cannot read untracked file {path!r}: {reason}")


class UnsupportedUntrackedFileError(GitStateError):
    """Raised for an untracked entry whose type cannot be hashed safely."""

    def __init__(self, path: str, file_type: str) -> None:
        self.path = path
        self.file_type = file_type
        super().__init__(f"Unsupported untracked entry {path!r}: {file_type}")


class UnsupportedSubmoduleStateError(GitStateError):
    """Raised when nested submodule content cannot be bound exactly."""

    def __init__(self, path: str, status: str) -> None:
        self.path = path
        self.status = status
        super().__init__(
            f"Dirty submodule content cannot be fingerprinted exactly: "
            f"{path!r} ({status})"
        )


class ConcurrentRepositoryChangeError(GitStateError):
    """Raised when two immediate read-only captures do not agree."""


class FingerprintInputError(GitStateError):
    """Raised when a snapshot is internally inconsistent."""


__all__ = [
    "ActiveSessionExistsError",
    "ActiveSessionReadError",
    "AtomicWriteError",
    "BaselineStateChangedError",
    "CommandConfigurationError",
    "CommandRunnerError",
    "ConcurrentRepositoryChangeError",
    "FingerprintInputError",
    "GitCommandError",
    "GitCommandTimeoutError",
    "GitExecutableNotFoundError",
    "GitStateError",
    "MalformedGitOutputError",
    "MissingCommandError",
    "NotGitRepositoryError",
    "ReceiptError",
    "ReceiptReadError",
    "RepositoryPathError",
    "StorageCleanupError",
    "StorageError",
    "StorageLockError",
    "StorageSafetyError",
    "UnbornHeadError",
    "UnsafeGitConfigurationError",
    "UnsafeRepositoryPathError",
    "UnsupportedSubmoduleStateError",
    "UnsupportedUntrackedFileError",
    "UntrackedFileReadError",
    "UntrackedFileTooLargeError",
    "UntrackedTotalTooLargeError",
]
