"""Controlled execution of one explicitly declared check command."""

import ctypes
import hashlib
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, cast

from receipt.errors import CommandRunnerError
from receipt.models import (
    CommandExecution,
    CommandExpectation,
    CommandLaunchError,
    CommandOutcome,
    CommandSpec,
    OutputEvidence,
    ShellMode,
)

DEFAULT_TERMINAL_OUTPUT_BYTES = 8 * 1024
_READ_CHUNK_BYTES = 64 * 1024
_WAIT_POLL_SECONDS = 0.05
_TERMINATION_GRACE_SECONDS = 0.5


@dataclass(frozen=True)
class CommandRunResult:
    """Execution evidence plus bounded raw previews for safe presentation."""

    execution: CommandExecution
    stdout_preview: bytes
    stderr_preview: bytes


@dataclass(frozen=True)
class _CaptureResult:
    evidence: OutputEvidence
    preview: bytes


class _StreamCapture:
    def __init__(
        self,
        stream: IO[bytes],
        output_path: Path,
        evidence_path: str,
        preview_limit: int,
    ) -> None:
        self._stream = stream
        self._output_path = output_path
        self._evidence_path = evidence_path
        self._preview_limit = preview_limit
        self._digest = hashlib.sha256()
        self._byte_count = 0
        self._preview = bytearray()
        self._error: BaseException | None = None
        self._thread = threading.Thread(
            target=self._capture,
            name=f"receipt-output-{output_path.name}",
            daemon=True,
        )

    def start(self) -> None:
        self._thread.start()

    def _capture(self) -> None:
        write_failed = False
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            flags |= getattr(os, "O_BINARY", 0)
            descriptor = os.open(self._output_path, flags, 0o600)
            with os.fdopen(descriptor, "wb", closefd=True) as output:
                while True:
                    chunk = self._stream.read(_READ_CHUNK_BYTES)
                    if not chunk:
                        break
                    self._digest.update(chunk)
                    self._byte_count += len(chunk)
                    if len(self._preview) < self._preview_limit:
                        remaining = self._preview_limit - len(self._preview)
                        self._preview.extend(chunk[:remaining])
                    if not write_failed:
                        try:
                            output.write(chunk)
                        except OSError as error:
                            self._error = error
                            write_failed = True
                if not write_failed:
                    output.flush()
                    os.fsync(output.fileno())
        except BaseException as error:
            self._error = error
            while True:
                try:
                    chunk = self._stream.read(_READ_CHUNK_BYTES)
                except OSError:
                    break
                if not chunk:
                    break
        finally:
            self._stream.close()

    def finish(self) -> _CaptureResult:
        self._thread.join(timeout=5)
        if self._thread.is_alive():
            self._stream.close()
            self._thread.join(timeout=1)
            raise CommandRunnerError(
                "A command output pipe remained open after process termination."
            )
        if self._error is not None:
            raise CommandRunnerError(
                "Command output could not be stored."
            ) from self._error
        return _CaptureResult(
            evidence=OutputEvidence(
                path=self._evidence_path,
                sha256=self._digest.hexdigest(),
                bytes=self._byte_count,
                terminal_output_truncated=self._byte_count > len(self._preview),
            ),
            preview=bytes(self._preview),
        )


def _windows_system_directory() -> Path:
    if os.name != "nt":
        raise CommandRunnerError("Windows system directory requested off Windows.")
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    kernel32.GetSystemDirectoryW.restype = wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32_768)
    length = kernel32.GetSystemDirectoryW(buffer, len(buffer))
    if length == 0 or length >= len(buffer):
        raise CommandRunnerError("Windows system directory cannot be resolved.")
    return Path(buffer.value)


def default_shell_executable() -> str:
    """Resolve the platform shell without searching the repository or PATH."""
    candidate = (
        _windows_system_directory() / "cmd.exe" if os.name == "nt" else Path("/bin/sh")
    )
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as error:
        raise CommandRunnerError("Platform shell executable is unavailable.") from error
    if not resolved.is_file():
        raise CommandRunnerError("Platform shell executable is unavailable.")
    return str(resolved)


def _validate_runner_paths(
    repository_root: Path,
    stdout_path: Path,
    stderr_path: Path,
    stdout_evidence_path: str,
    stderr_evidence_path: str,
) -> Path:
    try:
        root = repository_root.resolve(strict=True)
        receipt_root = (root / ".receipt").resolve(strict=True)
        stdout_parent = stdout_path.parent.resolve(strict=True)
        stderr_parent = stderr_path.parent.resolve(strict=True)
    except OSError as error:
        raise CommandRunnerError(
            "Command evidence directory is unavailable."
        ) from error
    if (
        not root.is_dir()
        or not receipt_root.is_dir()
        or not receipt_root.is_relative_to(root)
    ):
        raise CommandRunnerError("Command evidence directory is unavailable.")
    if (
        not stdout_parent.is_relative_to(receipt_root)
        or not stderr_parent.is_relative_to(receipt_root)
        or stdout_path == stderr_path
    ):
        raise CommandRunnerError("Command evidence paths must stay under .receipt/.")
    for evidence_path in (stdout_evidence_path, stderr_evidence_path):
        path = evidence_path.replace("\\", "/")
        if (
            not path.startswith(".receipt/evidence/")
            or path.startswith("/")
            or any(part in {"", ".", ".."} for part in path.split("/"))
        ):
            raise CommandRunnerError("Command evidence reference is unsafe.")
    if stdout_path.exists() or stderr_path.exists():
        raise CommandRunnerError("Command evidence output already exists.")
    return root


def _write_empty_evidence(path: Path, evidence_path: str) -> _CaptureResult:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_BINARY", 0)
    try:
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "wb", closefd=True) as output:
            output.flush()
            os.fsync(output.fileno())
    except OSError as error:
        raise CommandRunnerError("Command output could not be stored.") from error
    return _CaptureResult(
        evidence=OutputEvidence(
            path=evidence_path,
            sha256=hashlib.sha256(b"").hexdigest(),
            bytes=0,
            terminal_output_truncated=False,
        ),
        preview=b"",
    )


def _create_windows_job(process: subprocess.Popen[bytes]) -> int | None:
    if os.name != "nt":
        return None

    from ctypes import wintypes

    class _BasicLimitInformation(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimitInformation),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return None
    assigned = False
    try:
        information = _ExtendedLimitInformation()
        information.BasicLimitInformation.LimitFlags = 0x00002000
        configured = kernel32.SetInformationJobObject(
            job,
            9,
            ctypes.byref(information),
            ctypes.sizeof(information),
        )
        process_handle = wintypes.HANDLE(int(vars(process)["_handle"]))
        assigned = bool(
            configured and kernel32.AssignProcessToJobObject(job, process_handle)
        )
        return int(job) if assigned else None
    finally:
        if not assigned:
            kernel32.CloseHandle(job)


def _resume_windows_process(process: subprocess.Popen[bytes]) -> None:
    if os.name != "nt":
        return
    from ctypes import wintypes

    class _ThreadEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ThreadID", wintypes.DWORD),
            ("th32OwnerProcessID", wintypes.DWORD),
            ("tpBasePri", wintypes.LONG),
            ("tpDeltaPri", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Thread32First.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_ThreadEntry),
    ]
    kernel32.Thread32First.restype = wintypes.BOOL
    kernel32.Thread32Next.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_ThreadEntry),
    ]
    kernel32.Thread32Next.restype = wintypes.BOOL
    kernel32.OpenThread.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel32.OpenThread.restype = wintypes.HANDLE
    kernel32.ResumeThread.argtypes = [wintypes.HANDLE]
    kernel32.ResumeThread.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000004, 0)
    invalid_handle = ctypes.c_void_p(-1).value
    if not snapshot or int(snapshot) == invalid_handle:
        raise CommandRunnerError("Windows command thread cannot be inspected.")
    resumed = False
    try:
        entry = _ThreadEntry()
        entry.dwSize = ctypes.sizeof(entry)
        has_entry = bool(kernel32.Thread32First(snapshot, ctypes.byref(entry)))
        while has_entry:
            if entry.th32OwnerProcessID == process.pid:
                thread = kernel32.OpenThread(
                    0x0002,
                    False,
                    entry.th32ThreadID,
                )
                if thread:
                    try:
                        if kernel32.ResumeThread(thread) != 0xFFFFFFFF:
                            resumed = True
                    finally:
                        kernel32.CloseHandle(thread)
            has_entry = bool(kernel32.Thread32Next(snapshot, ctypes.byref(entry)))
    finally:
        kernel32.CloseHandle(snapshot)
    if not resumed:
        raise CommandRunnerError("Windows command process could not be resumed.")


def _terminate_windows_tree(
    process: subprocess.Popen[bytes],
    job_handle: int | None,
) -> None:
    if job_handle is not None:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.TerminateJobObject(wintypes.HANDLE(job_handle), 1)
    else:
        taskkill = _windows_system_directory() / "taskkill.exe"
        with suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(
                [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                shell=False,
                timeout=5,
            )
        if process.poll() is None:
            process.kill()


def _close_windows_job(job_handle: int | None) -> None:
    if job_handle is None:
        return
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.CloseHandle(wintypes.HANDLE(job_handle))


def _terminate_posix_tree(process: subprocess.Popen[bytes]) -> None:
    killpg = cast(Callable[[int, int], None], vars(os)["killpg"])
    try:
        killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + _TERMINATION_GRACE_SECONDS
    while time.monotonic() < deadline:
        try:
            killpg(process.pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.02)
    with suppress(ProcessLookupError):
        killpg(process.pid, int(vars(signal)["SIGKILL"]))


def _terminate_process_tree(
    process: subprocess.Popen[bytes],
    windows_job: int | None,
) -> None:
    if os.name == "nt":
        _terminate_windows_tree(process, windows_job)
    else:
        _terminate_posix_tree(process)
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=2)


def _finish_remaining_descendants(
    process: subprocess.Popen[bytes],
    windows_job: int | None,
) -> None:
    if os.name == "nt":
        _close_windows_job(windows_job)
    else:
        _terminate_posix_tree(process)


def _wait_for_process(
    process: subprocess.Popen[bytes],
    timeout_seconds: float,
    cancellation_event: threading.Event | None,
) -> CommandOutcome:
    deadline = time.monotonic() + timeout_seconds
    while True:
        if cancellation_event is not None and cancellation_event.is_set():
            return CommandOutcome.CANCELLED
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return CommandOutcome.TIMED_OUT
        try:
            process.wait(timeout=min(_WAIT_POLL_SECONDS, remaining))
        except subprocess.TimeoutExpired:
            continue
        return CommandOutcome.COMPLETED


def run_command(
    command: CommandSpec,
    expectation: CommandExpectation,
    repository_root: Path,
    *,
    stdout_path: Path,
    stderr_path: Path,
    stdout_evidence_path: str,
    stderr_evidence_path: str,
    terminal_output_bytes: int = DEFAULT_TERMINAL_OUTPUT_BYTES,
    cancellation_event: threading.Event | None = None,
) -> CommandRunResult:
    """Run one approved command and stream complete output to local evidence."""
    if terminal_output_bytes < 0:
        raise ValueError("terminal_output_bytes cannot be negative")
    root = _validate_runner_paths(
        repository_root,
        stdout_path,
        stderr_path,
        stdout_evidence_path,
        stderr_evidence_path,
    )
    started_at = datetime.now(UTC)
    shell = command.shell_mode is ShellMode.EXPLICIT_SHELL
    invocation: tuple[str, ...] | str
    if shell:
        if command.shell_command is None:
            raise CommandRunnerError("Explicit shell command is missing.")
        invocation = command.shell_command
    else:
        invocation = command.argv

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        creationflags |= getattr(subprocess, "CREATE_SUSPENDED", 0x00000004)
    try:
        process = subprocess.Popen(
            invocation,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=shell,
            executable=command.shell_executable if shell else None,
            close_fds=True,
            start_new_session=os.name != "nt",
            creationflags=creationflags,
        )
    except (FileNotFoundError, OSError) as error:
        stdout = _write_empty_evidence(stdout_path, stdout_evidence_path)
        stderr = _write_empty_evidence(stderr_path, stderr_evidence_path)
        launch_error = (
            CommandLaunchError.EXECUTABLE_NOT_FOUND
            if isinstance(error, FileNotFoundError)
            else CommandLaunchError.OS_ERROR
        )
        execution = CommandExecution(
            command=command,
            expectation=expectation,
            outcome=CommandOutcome.LAUNCH_ERROR,
            started_at=started_at,
            ended_at=datetime.now(UTC),
            exit_code=None,
            expectation_met=False,
            timed_out=False,
            cancelled=False,
            launch_error=launch_error,
            stdout=stdout.evidence,
            stderr=stderr.evidence,
        )
        return CommandRunResult(
            execution=execution,
            stdout_preview=stdout.preview,
            stderr_preview=stderr.preview,
        )

    windows_job: int | None = None
    try:
        if os.name == "nt":
            windows_job = _create_windows_job(process)
            _resume_windows_process(process)
        if process.stdout is None or process.stderr is None:
            raise CommandRunnerError("Command output pipes were not created.")
    except BaseException:
        _terminate_process_tree(process, windows_job)
        _close_windows_job(windows_job)
        raise

    stdout_capture = _StreamCapture(
        process.stdout,
        stdout_path,
        stdout_evidence_path,
        terminal_output_bytes,
    )
    stderr_capture = _StreamCapture(
        process.stderr,
        stderr_path,
        stderr_evidence_path,
        terminal_output_bytes,
    )
    stdout_capture.start()
    stderr_capture.start()

    try:
        outcome = _wait_for_process(
            process,
            command.timeout_seconds,
            cancellation_event,
        )
    except KeyboardInterrupt:
        outcome = CommandOutcome.CANCELLED

    if outcome is CommandOutcome.COMPLETED:
        _finish_remaining_descendants(process, windows_job)
    else:
        _terminate_process_tree(process, windows_job)
        _close_windows_job(windows_job)

    stdout = stdout_capture.finish()
    stderr = stderr_capture.finish()
    exit_code = process.returncode
    if outcome is CommandOutcome.COMPLETED and exit_code is None:
        raise CommandRunnerError("Completed command has no process exit code.")
    expectation_met = (
        outcome is CommandOutcome.COMPLETED
        and exit_code is not None
        and expectation.matches(exit_code)
    )
    execution = CommandExecution(
        command=command,
        expectation=expectation,
        outcome=outcome,
        started_at=started_at,
        ended_at=datetime.now(UTC),
        exit_code=exit_code,
        expectation_met=expectation_met,
        timed_out=outcome is CommandOutcome.TIMED_OUT,
        cancelled=outcome is CommandOutcome.CANCELLED,
        launch_error=None,
        stdout=stdout.evidence,
        stderr=stderr.evidence,
    )
    return CommandRunResult(
        execution=execution,
        stdout_preview=stdout.preview,
        stderr_preview=stderr.preview,
    )


__all__ = [
    "DEFAULT_TERMINAL_OUTPUT_BYTES",
    "CommandRunResult",
    "default_shell_executable",
    "run_command",
]
