"""Release metadata, generated-contract, and automation tests for M8."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from receipt import __version__
from scripts.check_release_tag import check_tag
from scripts.check_secrets import scan_file
from scripts.cli_help_snapshots import INVOCATIONS, sync_snapshots
from scripts.sync_schemas import SCHEMAS, sync_schemas

ROOT = Path(__file__).resolve().parents[2]


def test_release_metadata_has_single_source_identity_and_bounded_dependencies() -> None:
    configuration = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = configuration["project"]

    assert project["name"] == "receipt-evidence"
    assert project["dynamic"] == ["version"]
    assert project["requires-python"] == ">=3.11"
    assert project["license"] == "Apache-2.0"
    assert project["scripts"] == {"receipt": "receipt.cli:app"}
    assert set(project["dependencies"]) == {
        "pydantic>=2.10,<3",
        "rich>=13.9,<15",
        "typer>=0.15,<1",
    }
    assert __version__ == "0.1.0"
    assert (ROOT / "src" / "receipt" / "py.typed").is_file()


def test_public_schemas_and_help_snapshots_are_current() -> None:
    assert len(SCHEMAS) == 3
    assert sync_schemas(write=False) == ()
    assert len(INVOCATIONS) == 5
    assert sync_snapshots(write=False) == ()


def test_release_tag_must_match_single_source_version() -> None:
    check_tag("v0.1.0")
    with pytest.raises(ValueError, match="must equal"):
        check_tag("v0.1.1")


def test_local_secret_scanner_reports_signatures_without_values(
    tmp_path: Path,
) -> None:
    safe = tmp_path / "safe.txt"
    safe.write_text("token examples are documentation, not credentials\n")
    assert scan_file(safe) == ()

    unsafe = tmp_path / "unsafe.txt"
    unsafe.write_text("AKIA" + ("A" * 16) + "\n")
    assert scan_file(unsafe) == (("aws-access-key", 1),)


def test_github_actions_are_commit_pinned_and_release_is_manual_only() -> None:
    workflows = tuple((ROOT / ".github" / "workflows").glob("*.yml"))
    assert {path.name for path in workflows} == {
        "ci.yml",
        "release.yml",
        "security.yml",
    }
    uses_pattern = re.compile(r"^\s*uses:\s+\S+@([0-9a-f]{40})(?:\s+#.*)?$")
    for workflow in workflows:
        for line in workflow.read_text(encoding="utf-8").splitlines():
            if "uses:" not in line:
                continue
            assert uses_pattern.match(line), f"unpinned action in {workflow}: {line}"

    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
        encoding="utf-8"
    )
    assert "workflow_dispatch:" in release
    assert "inputs.publish" in release
    assert "startsWith(github.ref, 'refs/tags/v')" in release
    assert "id-token: write" in release
    assert "password:" not in release
    assert "api-token:" not in release


def test_release_documentation_and_examples_are_shipped() -> None:
    required = (
        "CHANGELOG.md",
        "CODE_OF_CONDUCT.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "docs/INSTALLATION.md",
        "docs/RELEASE_PROCESS.md",
        "docs/releases/V0.1.0.md",
        "examples/bug-fix/expected-output.txt",
        "examples/test-greenwashing/expected-output.txt",
        "examples/stale-receipt/expected-output.txt",
    )
    assert all((ROOT / path).is_file() for path in required)
