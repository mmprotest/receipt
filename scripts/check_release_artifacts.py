"""Validate the v0.1 source distribution and wheel without installing them."""

from __future__ import annotations

import argparse
import ast
import base64
import csv
import hashlib
import io
import re
import tarfile
import tomllib
import zipfile
from dataclasses import dataclass
from email.message import Message
from email.parser import BytesParser
from pathlib import Path, PurePosixPath

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_SCHEMAS = (
    "active-v1.schema.json",
    "cli-output-v1.schema.json",
    "receipt-v1.schema.json",
)


class ArtifactError(RuntimeError):
    """A release archive is missing or internally inconsistent."""


@dataclass(frozen=True)
class ReleaseIdentity:
    """Single-source release identity derived from project files."""

    distribution: str
    normalized_distribution: str
    version: str


def _version_from_source(root: Path) -> str:
    module = root / "src" / "receipt" / "__init__.py"
    tree = ast.parse(module.read_text(encoding="utf-8"), filename=str(module))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "__version__"
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            return node.value.value
    raise ArtifactError("src/receipt/__init__.py has no literal __version__")


def release_identity(root: Path = PROJECT_ROOT) -> ReleaseIdentity:
    """Read distribution name and single-source version."""
    configuration = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project = configuration.get("project")
    if not isinstance(project, dict) or not isinstance(project.get("name"), str):
        raise ArtifactError("pyproject.toml has no project.name")
    name = project["name"]
    return ReleaseIdentity(
        distribution=name,
        normalized_distribution=re.sub(r"[-_.]+", "_", name).lower(),
        version=_version_from_source(root),
    )


def _one(paths: tuple[Path, ...], label: str) -> Path:
    if len(paths) != 1:
        rendered = ", ".join(path.name for path in paths) or "none"
        raise ArtifactError(f"expected one {label}; found {rendered}")
    return paths[0]


def locate_artifacts(
    directory: Path,
    identity: ReleaseIdentity,
) -> tuple[Path, Path]:
    """Find exactly one wheel and source distribution for this release."""
    prefix = f"{identity.normalized_distribution}-{identity.version}"
    wheel = _one(tuple(directory.glob(f"{prefix}-*.whl")), "wheel")
    source = _one(tuple(directory.glob(f"{prefix}.tar.gz")), "sdist")
    unexpected = tuple(
        path
        for path in directory.iterdir()
        if path.is_file()
        and path.suffix in {".whl", ".gz"}
        and path not in {wheel, source}
    )
    if unexpected:
        raise ArtifactError(
            "dist contains unexpected archives: "
            + ", ".join(path.name for path in unexpected)
        )
    return wheel, source


def _safe_members(names: tuple[str, ...], label: str) -> None:
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name:
            raise ArtifactError(f"{label} contains unsafe path {name!r}")


def _metadata(archive: zipfile.ZipFile, names: tuple[str, ...]) -> Message:
    matches = tuple(name for name in names if name.endswith(".dist-info/METADATA"))
    path = _one(tuple(Path(name) for name in matches), "wheel METADATA").as_posix()
    return BytesParser().parsebytes(archive.read(path))


def _assert_metadata(metadata: Message, identity: ReleaseIdentity) -> None:
    if metadata["Name"] != identity.distribution:
        raise ArtifactError("wheel metadata distribution name disagrees")
    if metadata["Version"] != identity.version:
        raise ArtifactError("wheel metadata version disagrees")
    if metadata["Requires-Python"] != ">=3.11":
        raise ArtifactError("wheel metadata Python bound disagrees")
    if metadata["License-Expression"] != "Apache-2.0":
        raise ArtifactError("wheel metadata licence expression disagrees")
    requirements = tuple(metadata.get_all("Requires-Dist", ()))
    expected_names = {"pydantic", "rich", "typer"}
    observed_names = {
        requirement.split(";", 1)[0]
        .split("[", 1)[0]
        .split("<", 1)[0]
        .split(">", 1)[0]
        .split("=", 1)[0]
        .strip()
        .lower()
        for requirement in requirements
    }
    if observed_names != expected_names:
        raise ArtifactError(
            f"wheel runtime dependencies disagree: {sorted(observed_names)}"
        )
    required_bounds = {
        "pydantic": ("<3", ">=2.10"),
        "rich": ("<15", ">=13.9"),
        "typer": ("<1", ">=0.15"),
    }
    for requirement in requirements:
        name = re.split(r"[<>=\[;]", requirement, maxsplit=1)[0].strip().lower()
        if name not in required_bounds:
            continue
        if not all(bound in requirement for bound in required_bounds[name]):
            raise ArtifactError(f"dependency is not bounded as expected: {requirement}")


def _assert_record(archive: zipfile.ZipFile, names: tuple[str, ...]) -> None:
    record_names = tuple(name for name in names if name.endswith(".dist-info/RECORD"))
    record_path = _one(
        tuple(Path(name) for name in record_names),
        "wheel RECORD",
    ).as_posix()
    rows = tuple(csv.reader(io.StringIO(archive.read(record_path).decode("utf-8"))))
    recorded_paths = {row[0] for row in rows}
    if recorded_paths != set(names):
        missing = sorted(set(names) - recorded_paths)
        extra = sorted(recorded_paths - set(names))
        raise ArtifactError(f"wheel RECORD mismatch: missing={missing}, extra={extra}")
    for row in rows:
        if len(row) != 3:
            raise ArtifactError("wheel RECORD has a malformed row")
        path, digest, size = row
        if path == record_path:
            if digest or size:
                raise ArtifactError("wheel RECORD self-row must omit hash and size")
            continue
        data = archive.read(path)
        encoded = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
        expected_digest = f"sha256={encoded.decode('ascii')}"
        if digest != expected_digest or size != str(len(data)):
            raise ArtifactError(f"wheel RECORD integrity mismatch for {path}")


def check_wheel(
    path: Path,
    identity: ReleaseIdentity,
    root: Path = PROJECT_ROOT,
) -> None:
    """Validate wheel metadata, contents, schemas, entry point, and RECORD."""
    with zipfile.ZipFile(path) as archive:
        names = tuple(name for name in archive.namelist() if not name.endswith("/"))
        _safe_members(names, "wheel")
        required = {
            "receipt/__init__.py",
            "receipt/cli.py",
            "receipt/py.typed",
            *(f"receipt/schemas/{schema}" for schema in PUBLIC_SCHEMAS),
        }
        missing = sorted(required - set(names))
        if missing:
            raise ArtifactError(f"wheel is missing: {missing}")
        forbidden_prefixes = ("benchmarks/", "examples/", "scripts/", "tests/")
        forbidden = [name for name in names if name.startswith(forbidden_prefixes)]
        if forbidden:
            raise ArtifactError(f"wheel contains development files: {forbidden}")
        metadata = _metadata(archive, names)
        _assert_metadata(metadata, identity)
        entry_points = _one(
            tuple(
                Path(name)
                for name in names
                if name.endswith(".dist-info/entry_points.txt")
            ),
            "entry_points.txt",
        ).as_posix()
        if "receipt = receipt.cli:app" not in archive.read(entry_points).decode(
            "utf-8"
        ):
            raise ArtifactError("wheel does not expose the receipt console script")
        for schema in PUBLIC_SCHEMAS:
            packaged = archive.read(f"receipt/schemas/{schema}")
            source = (root / "schemas" / schema).read_bytes()
            if packaged != source:
                raise ArtifactError(f"packaged schema differs: {schema}")
        _assert_record(archive, names)
        bad_cache = [
            name
            for name in names
            if "__pycache__" in name or name.endswith((".pyc", ".pyo"))
        ]
        if bad_cache:
            raise ArtifactError(f"wheel contains Python cache files: {bad_cache}")


def check_sdist(
    path: Path,
    identity: ReleaseIdentity,
) -> None:
    """Validate source-distribution contents and path safety."""
    with tarfile.open(path, mode="r:gz") as archive:
        members = tuple(member for member in archive.getmembers() if member.isfile())
        names = tuple(member.name for member in members)
        _safe_members(names, "sdist")
        prefixes = {PurePosixPath(name).parts[0] for name in names}
        if len(prefixes) != 1:
            raise ArtifactError("sdist must have one top-level directory")
        prefix = next(iter(prefixes))
        if identity.version not in prefix:
            raise ArtifactError("sdist top-level directory omits version")
        required_suffixes = {
            "CHANGELOG.md",
            "CODE_OF_CONDUCT.md",
            "CONTRIBUTING.md",
            "LICENSE",
            "README.md",
            "SECURITY.md",
            "pyproject.toml",
            "uv.lock",
            "benchmarks/manifest.json",
            "docs/RECEIPT_SCHEMA.md",
            "examples/bug-fix/README.md",
            "schemas/active-v1.schema.json",
            "schemas/cli-output-v1.schema.json",
            "schemas/receipt-v1.schema.json",
            "scripts/check_release_artifacts.py",
            "src/receipt/py.typed",
        }
        observed_suffixes = {"/".join(PurePosixPath(name).parts[1:]) for name in names}
        missing = sorted(required_suffixes - observed_suffixes)
        if missing:
            raise ArtifactError(f"sdist is missing: {missing}")
        bad_cache = [
            name
            for name in names
            if "__pycache__" in name or name.endswith((".pyc", ".pyo"))
        ]
        if bad_cache:
            raise ArtifactError(f"sdist contains Python cache files: {bad_cache}")


def check_artifacts(
    directory: Path,
    root: Path = PROJECT_ROOT,
) -> tuple[Path, Path]:
    """Validate and return the wheel and source distribution."""
    identity = release_identity(root)
    wheel, source = locate_artifacts(directory, identity)
    check_wheel(wheel, identity, root)
    check_sdist(source, identity)
    return wheel, source


def main(arguments: list[str] | None = None) -> int:
    """CLI used by local release checks and GitHub Actions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=PROJECT_ROOT / "dist")
    options = parser.parse_args(arguments)
    try:
        wheel, source = check_artifacts(options.dist.resolve())
    except (ArtifactError, OSError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(f"Package integrity: FAIL: {error}")
        return 1
    print(f"Package integrity: PASS: {wheel.name}, {source.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "PROJECT_ROOT",
    "PUBLIC_SCHEMAS",
    "ArtifactError",
    "ReleaseIdentity",
    "check_artifacts",
    "check_sdist",
    "check_wheel",
    "locate_artifacts",
    "main",
    "release_identity",
]
