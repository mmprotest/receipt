"""Unit tests for stable Git plumbing parsers and path safety."""

import pytest

from receipt.errors import (
    MalformedGitOutputError,
    UnsafeRepositoryPathError,
)
from receipt.git_state import (
    normalize_repository_path,
    parse_name_status,
    parse_numstat,
    parse_porcelain_v2,
)
from receipt.models import ChangeStatus

OID_A = b"a" * 40
OID_B = b"b" * 40


def test_normalize_repository_path_accepts_portable_unicode_path() -> None:
    assert normalize_repository_path("src/space and ünicode.py") == (
        "src/space and ünicode.py"
    )


@pytest.mark.parametrize(
    "unsafe_path",
    ("", "/absolute", "../escape", "a/../escape", "./local", "a//b", "C:/escape"),
)
def test_normalize_repository_path_rejects_unsafe_paths(unsafe_path: str) -> None:
    with pytest.raises(UnsafeRepositoryPathError):
        normalize_repository_path(unsafe_path)


def test_parse_porcelain_v2_handles_ordinary_rename_and_untracked() -> None:
    ordinary = (
        b"1 M. N... 100644 100644 100644 "
        + OID_A
        + b" "
        + OID_B
        + b" src/space name.txt\0"
    )
    renamed = (
        b"2 R. N... 100644 100644 100644 "
        + OID_A
        + b" "
        + OID_B
        + b" R100 renamed \xc3\xbc.txt\0old name.txt\0"
    )
    untracked = b"? binary \xc3\xbc.bin\0"

    statuses = parse_porcelain_v2(ordinary + renamed + untracked)
    by_path = {status.path: status for status in statuses}

    assert by_path["src/space name.txt"].index_status is ChangeStatus.MODIFIED
    assert by_path["renamed ü.txt"].index_status is ChangeStatus.RENAMED
    assert by_path["renamed ü.txt"].previous_path == "old name.txt"
    assert by_path["renamed ü.txt"].rename_score == 100
    assert by_path["binary ü.bin"].untracked is True


def test_parse_porcelain_v2_rejects_unknown_record() -> None:
    with pytest.raises(MalformedGitOutputError):
        parse_porcelain_v2(b"! ignored.txt\0")


def test_parse_name_status_recognizes_copy_metadata() -> None:
    records = parse_name_status(b"C100\0source.txt\0copy \xc3\xbc.txt\0")

    assert len(records) == 1
    assert records[0].status is ChangeStatus.COPIED
    assert records[0].previous_path == "source.txt"
    assert records[0].path == "copy ü.txt"
    assert records[0].score == 100


def test_parse_numstat_handles_text_binary_and_rename() -> None:
    data = (
        b"2\t1\tplain.txt\x00-\t-\tbinary.bin\x000\t0\t\x00old.txt\x00renamed.txt\x00"
    )

    records = {record.path: record for record in parse_numstat(data)}

    assert records["plain.txt"].additions == 2
    assert records["plain.txt"].deletions == 1
    assert records["binary.bin"].binary is True
    assert records["renamed.txt"].previous_path == "old.txt"


def test_parse_numstat_rejects_inconsistent_binary_counts() -> None:
    with pytest.raises(MalformedGitOutputError):
        parse_numstat(b"-\t1\tbroken.bin\0")
