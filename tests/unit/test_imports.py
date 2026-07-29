"""Package import smoke tests."""

from importlib import import_module

import pytest

MODULES = (
    "receipt",
    "receipt.checks",
    "receipt.cli",
    "receipt.commands",
    "receipt.errors",
    "receipt.git_state",
    "receipt.hashing",
    "receipt.models",
    "receipt.output",
    "receipt.policies",
    "receipt.presentation",
    "receipt.storage",
)


@pytest.mark.parametrize("module_name", MODULES)
def test_public_modules_import(module_name: str) -> None:
    assert import_module(module_name).__name__ == module_name
