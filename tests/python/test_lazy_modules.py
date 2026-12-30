# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Each ``__init__.py`` lists its ``riscv_udb`` imports in ``__lazy_modules__`` (PEP 810)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[2] / "src/riscv_udb"
INITS = sorted(PACKAGE.rglob("__init__.py"))


def _imports(tree: ast.Module) -> dict[str, list[ast.alias]]:
    imports: dict[str, list[ast.alias]] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module != "__future__":
            imports.setdefault(node.module or "", []).extend(node.names)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.setdefault(alias.name, [])
    return imports


def _lazy_modules(tree: ast.Module) -> set[str] | None:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__lazy_modules__"
            for target in node.targets
        ):
            return set(ast.literal_eval(node.value))
    return None


@pytest.mark.parametrize("path", INITS, ids=lambda path: str(path.relative_to(PACKAGE)))
def test_lazy_modules_match_the_imports(path: Path) -> None:
    tree = ast.parse(path.read_text())
    imports = _imports(tree)
    own = {module for module in imports if module.startswith("riscv_udb")}
    lazy = _lazy_modules(tree)
    if not own:
        assert lazy is None
        return
    assert lazy is not None, "add __lazy_modules__"
    assert own <= lazy, "add the new imports to __lazy_modules__"
    assert lazy <= imports.keys(), "remove the old modules from __lazy_modules__"


@pytest.mark.parametrize("path", INITS, ids=lambda path: str(path.relative_to(PACKAGE)))
def test_reexported_names_do_not_hide_submodules(path: Path) -> None:
    # A lazy re-export with the name of a submodule changes to the module when the submodule loads.
    package = ".".join(("riscv_udb", *path.parent.relative_to(PACKAGE).parts))
    for module, names in _imports(ast.parse(path.read_text())).items():
        if module == package:
            continue
        for alias in names:
            name = alias.asname or alias.name
            assert not (path.parent / f"{name}.py").exists(), f"{module}.{alias.name}"
            assert not (path.parent / name / "__init__.py").exists(), f"{module}.{alias.name}"
