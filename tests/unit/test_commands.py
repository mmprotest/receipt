"""Unit tests for start configuration precedence and validation."""

import os
from pathlib import Path

import pytest

from receipt.commands import StartOptions, resolve_start_request
from receipt.errors import CommandConfigurationError
from receipt.models import ExpectationKind, ShellMode


def test_cli_fields_override_config_while_unspecified_fields_fall_back(
    tmp_path: Path,
) -> None:
    (tmp_path / ".receipt.toml").write_text(
        """
claim = "Config claim"

[[checks]]
name = "configured"
command = ["config-command", "config-arg"]
before = "fail"
after = "exit:3"
timeout_seconds = 9

[scope]
allowed = ["config/**"]
forbidden = [".github/**"]
max_files = 8

[integrity]
allow_no_change = true
tests_may_change = true
ci_may_change = false
dependencies_may_change = true
block_deleted_files = false
block_new_skips = false
block_removed_assertions = false
block_increased_timeouts = true
block_increased_retries = true

[classification]
test_files = ["quality/**"]
ci_files = ["automation/**"]
dependency_manifests = ["deps/**"]
dependency_lockfiles = ["locks/**"]

[limits]
terminal_output_bytes = 1234
max_untracked_file_bytes = 2000
max_untracked_total_bytes = 3000
evidence_warning_bytes = 4000
retained_run_warning = 5
""".strip(),
        encoding="utf-8",
    )

    request = resolve_start_request(
        tmp_path,
        StartOptions(
            claim="CLI claim",
            check="cli-command",
            check_args=("one", "two words"),
            before="exit:7",
            timeout_seconds=2.5,
            allow_no_change=False,
            allowed_paths=("cli/**",),
            max_files=3,
            tests_may_change=False,
            block_new_skips=True,
            test_files=("cli-tests/**",),
            terminal_output_bytes=4321,
            max_untracked_total_bytes=5000,
        ),
    )

    assert request.claim == "CLI claim"
    assert request.command.argv == ("cli-command", "one", "two words")
    assert request.command.name is None
    assert request.command.timeout_seconds == 2.5
    assert request.before.exit_code == 7
    assert request.after.exit_code == 3
    assert request.allow_no_change is False
    assert request.policies.allowed_paths == ("cli/**",)
    assert request.policies.forbidden_paths == (".github/**",)
    assert request.policies.max_files == 3
    assert request.policies.tests_may_change is False
    assert request.policies.ci_may_change is False
    assert request.policies.dependencies_may_change is True
    assert request.policies.block_deleted_files is False
    assert request.policies.block_new_skips is True
    assert request.policies.block_removed_assertions is False
    assert request.policies.block_increased_timeouts is True
    assert request.policies.block_increased_retries is True
    assert request.policies.classification.test_files == ("cli-tests/**",)
    assert request.policies.classification.ci_files == ("automation/**",)
    assert request.policies.classification.dependency_manifests == ("deps/**",)
    assert request.policies.classification.dependency_lockfiles == ("locks/**",)
    assert request.limits.terminal_output_bytes == 4321
    assert request.limits.max_untracked_file_bytes == 2000
    assert request.limits.max_untracked_total_bytes == 5000
    assert request.limits.evidence_warning_bytes == 4000
    assert request.limits.retained_run_warning == 5


def test_config_supplies_one_direct_check_without_executing_it(
    tmp_path: Path,
) -> None:
    marker = tmp_path / "must-not-run.txt"
    (tmp_path / ".receipt.toml").write_text(
        f"""
claim = "Configured"

[[checks]]
command = ["python", "-c", "open({marker.as_posix()!r}, 'w').write('ran')"]
before = "pass"
after = "pass"
""".strip(),
        encoding="utf-8",
    )

    request = resolve_start_request(tmp_path, StartOptions())

    assert request.command.shell_mode is ShellMode.DIRECT
    assert request.before.kind is ExpectationKind.PASS
    assert marker.exists() is False


def test_safe_defaults_are_fail_then_pass_and_protected_integrity(
    tmp_path: Path,
) -> None:
    request = resolve_start_request(
        tmp_path,
        StartOptions(claim="Defaults", check="command"),
    )

    assert request.before.kind is ExpectationKind.FAIL
    assert request.after.kind is ExpectationKind.PASS
    assert request.allow_no_change is False
    assert request.command.timeout_seconds == 120
    assert request.policies.tests_may_change is False
    assert request.policies.ci_may_change is False
    assert request.policies.dependencies_may_change is False
    assert request.policies.block_deleted_files is True
    assert request.policies.block_new_skips is True
    assert request.policies.block_removed_assertions is True
    assert request.policies.block_increased_timeouts is False
    assert request.policies.block_increased_retries is False
    assert request.limits.terminal_output_bytes == 8 * 1024
    assert request.limits.max_untracked_file_bytes == 16 * 1024 * 1024
    assert request.limits.max_untracked_total_bytes == 64 * 1024 * 1024
    assert request.limits.evidence_warning_bytes == 100 * 1024 * 1024
    assert request.limits.retained_run_warning == 100


def test_empty_configured_classifiers_intentionally_replace_defaults(
    tmp_path: Path,
) -> None:
    (tmp_path / ".receipt.toml").write_text(
        """
claim = "No classifiers"

[[checks]]
command = ["command"]

[classification]
test_files = []
ci_files = []
dependency_manifests = []
dependency_lockfiles = []
""".strip(),
        encoding="utf-8",
    )

    request = resolve_start_request(tmp_path, StartOptions())

    assert request.policies.classification.test_files == ()
    assert request.policies.classification.ci_files == ()
    assert request.policies.classification.dependency_manifests == ()
    assert request.policies.classification.dependency_lockfiles == ()


@pytest.mark.parametrize(
    "config",
    (
        "[[checks]]\ncommand=['one']\n[[checks]]\ncommand=['two']",
        "unknown = true",
        "[[checks]]\ncommand = 'not-an-array'",
        "[scope]\nmax_files = 0",
        "[limits]\nmax_untracked_file_bytes=10\nmax_untracked_total_bytes=9",
    ),
)
def test_invalid_configuration_fails_closed(
    tmp_path: Path,
    config: str,
) -> None:
    (tmp_path / ".receipt.toml").write_text(config, encoding="utf-8")

    with pytest.raises(CommandConfigurationError):
        resolve_start_request(
            tmp_path,
            StartOptions(claim="Claim", check="command"),
        )


def test_check_arg_without_cli_check_is_rejected(tmp_path: Path) -> None:
    (tmp_path / ".receipt.toml").write_text(
        "claim='Claim'\n[[checks]]\ncommand=['configured']",
        encoding="utf-8",
    )

    with pytest.raises(CommandConfigurationError):
        resolve_start_request(
            tmp_path,
            StartOptions(check_args=("unexpected",)),
        )


def test_delimiter_command_overrides_configured_command(tmp_path: Path) -> None:
    (tmp_path / ".receipt.toml").write_text(
        """
claim = "Configured"

[[checks]]
name = "configured command"
command = ["must-not-run"]
""".strip(),
        encoding="utf-8",
    )

    request = resolve_start_request(
        tmp_path,
        StartOptions(command_argv=("python", "-c", "pass")),
    )

    assert request.command.argv == ("python", "-c", "pass")
    assert request.command.name is None


@pytest.mark.parametrize(
    "options",
    (
        StartOptions(
            claim="Claim",
            check="direct",
            command_argv=("python",),
        ),
        StartOptions(
            claim="Claim",
            shell_check="echo shell",
            command_argv=("python",),
        ),
        StartOptions(
            claim="Claim",
            check_args=("arg",),
            command_argv=("python",),
        ),
    ),
)
def test_delimiter_command_conflicts_with_other_cli_command_forms(
    tmp_path: Path,
    options: StartOptions,
) -> None:
    with pytest.raises(CommandConfigurationError, match="after --"):
        resolve_start_request(tmp_path, options)


def test_shell_and_argv_modes_are_mutually_exclusive(tmp_path: Path) -> None:
    with pytest.raises(CommandConfigurationError):
        resolve_start_request(
            tmp_path,
            StartOptions(
                claim="Claim",
                check="direct",
                shell_check="echo shell",
            ),
        )


def test_configuration_symlink_is_not_followed(tmp_path: Path) -> None:
    outside = tmp_path / "outside.toml"
    outside.write_text("claim='outside'", encoding="utf-8")
    repository = tmp_path / "repository"
    repository.mkdir()
    try:
        os.symlink(outside, repository / ".receipt.toml")
    except OSError as error:
        pytest.skip(f"File symlinks are unavailable: {error}")

    with pytest.raises(CommandConfigurationError):
        resolve_start_request(
            repository,
            StartOptions(check="command"),
        )
