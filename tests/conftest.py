# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Shared fixtures and execution-layer policy for the Python test suite."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from functools import cache
from pathlib import Path

import pytest

from udb import Configuration, Database
from udb.database.schema import SchemaStore

ROOT = Path(__file__).parents[1]

IDL_CONFIG_TEST = "tests/python/architecture/test_idl_architecture_real.py"
IDL_CONFIGURATIONS = ("_", "rv32", "rv64", "qc_iu")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-goldens",
        action="store_true",
        help="replace reviewed golden files with current Python output",
    )
    parser.addoption(
        "--config",
        choices=IDL_CONFIGURATIONS,
        help="select one real-spec IDL configuration",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    require_tools = os.environ.get("UDB_REQUIRE_TOOLS") == "1"
    selected_config = config.getoption("--config")
    deselected: list[pytest.Item] = []
    for item in items:
        relative = Path(str(item.path)).resolve().relative_to(ROOT).as_posix()
        if relative == IDL_CONFIG_TEST and selected_config is not None:
            callspec = getattr(item, "callspec", None)
            if callspec is not None and callspec.params.get("name") != selected_config:
                deselected.append(item)
                continue
        for marker in item.iter_markers("needs_tool"):
            tool = str(marker.args[0])
            if shutil.which(tool) is not None:
                continue
            message = f"required external tool is unavailable: {tool}"
            if require_tools:
                raise pytest.UsageError(message)
            item.add_marker(pytest.mark.skip(reason=message))
    if deselected:
        items[:] = [item for item in items if item not in deselected]
        config.hook.pytest_deselected(items=deselected)


@pytest.fixture(scope="session")
def database() -> Database:
    return Database.bundled()


@pytest.fixture(scope="session")
def resolved(database: Database):
    return database.resolve()


@pytest.fixture(scope="session")
def configured(resolved) -> Callable[[str], object]:
    @cache
    def load(name: str):
        configuration = (
            Configuration.from_file(ROOT / "cfgs/mc100-32-full-example.yaml")
            if name == "full"
            else Configuration.builtin(name)
        )
        return resolved.configure(configuration)

    return load


@pytest.fixture(scope="session")
def configured_custom() -> Callable[[str], object]:
    @cache
    def load(name: str):
        configuration = Configuration.from_file(ROOT / "cfgs" / f"{name}.yaml")
        if configuration.overlay is None:
            database = Database.bundled().resolve()
        else:
            database = Database.bundled().resolve(
                overlays=(ROOT / "spec/custom/isa" / configuration.overlay,)
            )
        return database.configure(configuration)

    return load


@pytest.fixture(scope="session")
def schema_store() -> SchemaStore:
    root = Database.bundled().schemas_root
    assert root is not None
    return SchemaStore(root)


class Golden:
    """Compare output with reviewed files; rewrite them with ``--update-goldens``."""

    def __init__(self, update: bool) -> None:
        self.update = update

    def __call__(self, path: Path, content: bytes | str) -> None:
        payload = content.encode() if isinstance(content, str) else content
        if self.update:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        assert path.exists(), f"{path} is missing; run pytest --update-goldens"
        assert path.read_bytes() == payload, f"{path} differs; run pytest --update-goldens"

    def tree(self, root: Path, files: dict[str, bytes | str]) -> None:
        """Compare a complete directory. Update also removes files that are not in ``files``.

        REUSE ``.license`` sidecars are not compared.
        """
        if self.update and root.exists():
            for path in sorted(root.rglob("*"), reverse=True):
                relative = path.relative_to(root).as_posix()
                if path.is_file() and relative not in files and path.suffix != ".license":
                    path.unlink()
                elif path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
        for relative, content in files.items():
            self(root / relative, content)
        actual = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file() and path.suffix != ".license"
        }
        assert actual == set(files), f"{root} differs; run pytest --update-goldens"


@pytest.fixture(scope="session")
def golden(request: pytest.FixtureRequest) -> Golden:
    return Golden(request.config.getoption("--update-goldens"))
