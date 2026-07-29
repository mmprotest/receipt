"""Public command-line interface for baseline capture and receipt lifecycle."""

from typing import Annotated

import typer

from receipt import __version__, commands

app = typer.Typer(
    add_completion=False,
    context_settings={"help_option_names": ["-h", "--help"]},
    help="State-bound evidence for software changes.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"receipt {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            help="Show the Receipt version and exit.",
            is_eager=True,
        ),
    ] = False,
) -> None:
    """State-bound evidence for software changes."""


@app.command(
    help="Run one declared baseline check and create an active session.",
    options_metavar="[RECEIPT OPTIONS] [--]",
)
def start(
    claim: Annotated[
        str | None,
        typer.Option("--claim", help="Exact software-change claim."),
    ] = None,
    check: Annotated[
        str | None,
        typer.Option(
            "--check",
            help="Executable for direct argv mode; never interpreted by a shell.",
        ),
    ] = None,
    check_arg: Annotated[
        list[str] | None,
        typer.Option(
            "--check-arg",
            help="One exact argument for --check; repeat to preserve argument order.",
        ),
    ] = None,
    command: Annotated[
        list[str] | None,
        typer.Argument(
            metavar="COMMAND [COMMAND ARGUMENTS...]",
            help=(
                "Exact non-shell command vector after --; arguments are "
                "preserved in order."
            ),
        ),
    ] = None,
    shell_check: Annotated[
        str | None,
        typer.Option(
            "--shell-check",
            help="Explicit shell text. Mutually exclusive with --check.",
        ),
    ] = None,
    before: Annotated[
        str | None,
        typer.Option(
            "--before",
            help="Baseline expectation: pass, fail, or exit:<n>.",
        ),
    ] = None,
    after: Annotated[
        str | None,
        typer.Option(
            "--after",
            help="Stored verification expectation: pass, fail, or exit:<n>.",
        ),
    ] = None,
    timeout: Annotated[
        float | None,
        typer.Option(
            "--timeout",
            min=0.001,
            max=86_400,
            help="Check timeout in seconds.",
        ),
    ] = None,
    allow_no_change: Annotated[
        bool,
        typer.Option(
            "--allow-no-change",
            help=(
                "Allow verification when the repository still matches the "
                "captured baseline."
            ),
        ),
    ] = False,
    require_change: Annotated[
        bool,
        typer.Option(
            "--require-change",
            help="Explicitly require a repository change, overriding configuration.",
        ),
    ] = False,
    allow_change: Annotated[
        list[str] | None,
        typer.Option(
            "--allow-change",
            help="Stored allowed-path pattern; repeat as needed.",
        ),
    ] = None,
    forbid_change: Annotated[
        list[str] | None,
        typer.Option(
            "--forbid-change",
            help="Stored forbidden-path pattern; repeat as needed.",
        ),
    ] = None,
    max_files: Annotated[
        int | None,
        typer.Option(
            "--max-files",
            min=1,
            help="Stored maximum changed-file count.",
        ),
    ] = None,
    tests_may_change: Annotated[
        bool | None,
        typer.Option(
            "--tests-may-change/--no-tests-may-change",
            help="Store whether later policy evaluation may allow test changes.",
        ),
    ] = None,
    ci_may_change: Annotated[
        bool | None,
        typer.Option(
            "--ci-may-change/--no-ci-may-change",
            help="Store whether later policy evaluation may allow CI changes.",
        ),
    ] = None,
    dependencies_may_change: Annotated[
        bool | None,
        typer.Option(
            "--dependencies-may-change/--no-dependencies-may-change",
            help="Store whether dependency manifests and lockfiles may change.",
        ),
    ] = None,
    block_deleted_files: Annotated[
        bool | None,
        typer.Option(
            "--block-deleted-files/--no-block-deleted-files",
            help="Block deleted files during verification.",
        ),
    ] = None,
    block_new_skips: Annotated[
        bool | None,
        typer.Option(
            "--block-new-skips/--no-block-new-skips",
            help="Block newly added skip and xfail markers.",
        ),
    ] = None,
    block_removed_assertions: Annotated[
        bool | None,
        typer.Option(
            "--block-removed-assertions/--no-block-removed-assertions",
            help="Block possible removed assertion-like lines.",
        ),
    ] = None,
    block_increased_timeouts: Annotated[
        bool | None,
        typer.Option(
            "--block-increased-timeouts/--no-block-increased-timeouts",
            help="Make timeout-like increases blocking instead of warnings.",
        ),
    ] = None,
    block_increased_retries: Annotated[
        bool | None,
        typer.Option(
            "--block-increased-retries/--no-block-increased-retries",
            help="Make retry-like increases blocking instead of warnings.",
        ),
    ] = None,
    test_file: Annotated[
        list[str] | None,
        typer.Option(
            "--test-file",
            help="Test-file classifier pattern; repeat to replace defaults.",
        ),
    ] = None,
    ci_file: Annotated[
        list[str] | None,
        typer.Option(
            "--ci-file",
            help="CI-file classifier pattern; repeat to replace defaults.",
        ),
    ] = None,
    dependency_manifest: Annotated[
        list[str] | None,
        typer.Option(
            "--dependency-manifest",
            help="Dependency-manifest classifier; repeat to replace defaults.",
        ),
    ] = None,
    dependency_lockfile: Annotated[
        list[str] | None,
        typer.Option(
            "--dependency-lockfile",
            help="Dependency-lockfile classifier; repeat to replace defaults.",
        ),
    ] = None,
    terminal_output_bytes: Annotated[
        int | None,
        typer.Option(
            "--output-bytes",
            min=0,
            help="Maximum captured bytes shown per output stream; evidence stays full.",
        ),
    ] = None,
    max_untracked_file_bytes: Annotated[
        int | None,
        typer.Option(
            "--untracked-file",
            min=0,
            help="Maximum bytes hashed for one untracked file.",
        ),
    ] = None,
    max_untracked_total_bytes: Annotated[
        int | None,
        typer.Option(
            "--untracked-sum",
            min=0,
            help="Maximum total untracked bytes hashed in one state capture.",
        ),
    ] = None,
    evidence_warning_bytes: Annotated[
        int | None,
        typer.Option(
            "--evidence-limit",
            min=0,
            help="Warn when one session or receipt evidence set reaches this size.",
        ),
    ] = None,
    retained_run_warning: Annotated[
        int | None,
        typer.Option(
            "--run-warning",
            min=1,
            help="Warn when retained final receipt count reaches this value.",
        ),
    ] = None,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes",
            help="Run without interactive confirmations after showing the preview.",
        ),
    ] = False,
    replace: Annotated[
        bool,
        typer.Option(
            "--replace",
            help="Replace an active session only after a new baseline succeeds.",
        ),
    ] = False,
    quiet: Annotated[
        bool,
        typer.Option(
            "--quiet",
            help="Print only the final status on stdout; safety preview uses stderr.",
        ),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose",
            help="Show bounded check output and additional evidence details.",
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Emit one receipt-cli-output-v1 JSON envelope on stdout.",
        ),
    ] = False,
) -> None:
    """Capture declared baseline evidence."""
    exit_code = commands.start(
        commands.StartOptions(
            claim=claim,
            check=check,
            check_args=tuple(check_arg or ()),
            command_argv=tuple(command or ()),
            shell_check=shell_check,
            before=before,
            after=after,
            timeout_seconds=timeout,
            allow_no_change=True if allow_no_change else None,
            require_change=require_change,
            allowed_paths=(tuple(allow_change) if allow_change is not None else None),
            forbidden_paths=(
                tuple(forbid_change) if forbid_change is not None else None
            ),
            max_files=max_files,
            tests_may_change=tests_may_change,
            ci_may_change=ci_may_change,
            dependencies_may_change=dependencies_may_change,
            block_deleted_files=block_deleted_files,
            block_new_skips=block_new_skips,
            block_removed_assertions=block_removed_assertions,
            block_increased_timeouts=block_increased_timeouts,
            block_increased_retries=block_increased_retries,
            test_files=(tuple(test_file) if test_file is not None else None),
            ci_files=(tuple(ci_file) if ci_file is not None else None),
            dependency_manifests=(
                tuple(dependency_manifest) if dependency_manifest is not None else None
            ),
            dependency_lockfiles=(
                tuple(dependency_lockfile) if dependency_lockfile is not None else None
            ),
            terminal_output_bytes=terminal_output_bytes,
            max_untracked_file_bytes=max_untracked_file_bytes,
            max_untracked_total_bytes=max_untracked_total_bytes,
            evidence_warning_bytes=evidence_warning_bytes,
            retained_run_warning=retained_run_warning,
            yes=yes,
            replace=replace,
            quiet=quiet,
            verbose=verbose,
            json_output=json_output,
        )
    )
    if exit_code:
        raise typer.Exit(code=exit_code)


@app.command(help="Run the stored check and write an immutable final receipt.")
def verify(
    yes: Annotated[
        bool,
        typer.Option(
            "--yes",
            help="Run without confirmation after showing the stored command.",
        ),
    ] = False,
    quiet: Annotated[
        bool,
        typer.Option(
            "--quiet",
            help="Print only the final verdict on stdout; safety preview uses stderr.",
        ),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose",
            help="Show bounded check output and additional evidence details.",
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Emit one receipt-cli-output-v1 JSON envelope on stdout.",
        ),
    ] = False,
) -> None:
    """Verify the declared check and changed state."""
    exit_code = commands.verify(
        commands.VerifyOptions(
            yes=yes,
            quiet=quiet,
            verbose=verbose,
            json_output=json_output,
        )
    )
    if exit_code:
        raise typer.Exit(code=exit_code)


@app.command(help="Validate and show a final receipt, checking freshness by default.")
def show(
    run: Annotated[
        str | None,
        typer.Option("--run", help="Exact immutable receipt run ID."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Emit one receipt-cli-output-v1 envelope containing the receipt.",
        ),
    ] = False,
    markdown: Annotated[
        bool,
        typer.Option("--markdown", help="Emit a Markdown receipt summary."),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose/--compact",
            help="Show full local evidence details or the compact default.",
        ),
    ] = False,
    quiet: Annotated[
        bool,
        typer.Option(
            "--quiet",
            help="Print only freshness on stdout.",
        ),
    ] = False,
    no_state_check: Annotated[
        bool,
        typer.Option(
            "--no-state-check",
            help="DANGEROUS: display without comparing the current working tree.",
        ),
    ] = False,
) -> None:
    """Show the latest or selected immutable receipt."""
    exit_code = commands.show(
        commands.ShowOptions(
            run_id=run,
            json_output=json_output,
            markdown=markdown,
            verbose=verbose,
            quiet=quiet,
            no_state_check=no_state_check,
        )
    )
    if exit_code:
        raise typer.Exit(code=exit_code)


@app.command(help="Remove only confirmed Receipt-owned local data.")
def clean(
    active_only: Annotated[
        bool,
        typer.Option(
            "--active-only",
            help="Delete only active.json and its validated baseline evidence.",
        ),
    ] = False,
    run: Annotated[
        str | None,
        typer.Option(
            "--run",
            help="Delete exactly one final receipt run and its evidence.",
        ),
    ] = None,
    all_data: Annotated[
        bool,
        typer.Option(
            "--all",
            help="Explicitly select all recognized Receipt-owned data (the default).",
        ),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes",
            help="Delete without confirmation after showing the exact scope.",
        ),
    ] = False,
    quiet: Annotated[
        bool,
        typer.Option(
            "--quiet",
            help="Print only the final status on stdout; deletion scope uses stderr.",
        ),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose",
            help="List every selected Receipt-owned path before deletion.",
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Emit one receipt-cli-output-v1 JSON envelope on stdout.",
        ),
    ] = False,
) -> None:
    """Remove local Receipt data after confirmation."""
    exit_code = commands.clean(
        commands.CleanOptions(
            active_only=active_only,
            run_id=run,
            all_data=all_data,
            yes=yes,
            quiet=quiet,
            verbose=verbose,
            json_output=json_output,
        )
    )
    if exit_code:
        raise typer.Exit(code=exit_code)


if __name__ == "__main__":
    app()
