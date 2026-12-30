# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Load captured architecture IDL sources without reopening repository paths."""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

from riscv_udb.errors import DataError
from riscv_udb.idl.ast import (
    BitfieldDefinition,
    BuiltinEnumDefinition,
    EnumDefinition,
    GlobalWithInitialization,
    IncludeStatement,
    Isa,
    Node,
    StructDefinition,
    UserTypeName,
)
from riscv_udb.idl.parser import parse_isa
from riscv_udb.idl.passes._tree import clone
from riscv_udb.idl.source import IdlSource

if TYPE_CHECKING:
    from riscv_udb.database.database import Database
    from riscv_udb.source import SourceText


def global_ast(database: Database, *, entrypoint: str = "isa/globals.isa") -> Isa | None:
    """Flatten includes in source order, retaining each declaration's own span.

    Each call returns an independent tree: analyses memoize architecture-specific
    results on AST nodes, so a tree must not be shared between architectures.
    """
    pristine = _parsed_global_ast(database, entrypoint)
    return None if pristine is None else clone(pristine)  # type: ignore[return-value]


def global_definition(
    database: Database, name: str, *, entrypoint: str = "isa/globals.isa"
) -> GlobalWithInitialization | None:
    """Return an independent copy of the initialized global *name*, or None.

    This copies one definition, not the whole tree as `global_ast` does.
    """
    pristine = _parsed_global_ast(database, entrypoint)
    if pristine is None:
        return None
    for definition in pristine.definitions:
        if (
            isinstance(definition, GlobalWithInitialization)
            and definition.var_decl_with_init.lhs.name == name
        ):
            return clone(definition)  # type: ignore[return-value]
    return None


@cache
def _parsed_global_ast(database: Database, entrypoint: str) -> Isa | None:
    """Parse once per database; callers receive clones and never see this tree."""
    if not database.idl_sources:
        return None
    loaded: set[tuple[str, str]] = set()
    active: list[tuple[str, str]] = []
    definitions: list[Node] = []
    entry: Isa | None = None

    def visit(captured: SourceText) -> None:
        nonlocal entry
        identity = (captured.layer, captured.source)
        if identity in active:
            labels = [database.idl_source_layers[key].label for key in (*active, identity)]
            raise DataError(f"Cyclic IDL include: {' -> '.join(labels)}")
        if identity in loaded:
            return
        source = IdlSource(text=captured.text, label=captured.label)
        isa = parse_isa(source.text, source=source)
        if entry is None:
            entry = isa
        active.append(identity)
        for definition in isa.definitions:
            if isinstance(definition, IncludeStatement):
                visit(database.resolve_idl_include(captured, definition.filename))
            else:
                definitions.append(definition)
        active.pop()
        loaded.add(identity)

    try:
        captured_entry = database.idl_sources[entrypoint]
    except KeyError:
        raise DataError(
            f"Missing captured IDL source {entrypoint!r}, required by IDL entry point"
        ) from None
    visit(captured_entry)
    assert entry is not None
    types = [
        node
        for node in definitions
        if isinstance(
            node, (EnumDefinition, BuiltinEnumDefinition, BitfieldDefinition, StructDefinition)
        )
    ]
    type_names = {node.name for node in types}

    def dependencies(node: Node) -> set[str]:
        found = {node.name} if isinstance(node, UserTypeName) else set()
        for child in node.children:
            found.update(dependencies(child))
        return found

    ordered: list[Node] = []
    known: set[str] = set()
    while types:
        ready = [
            node for node in types if not ((dependencies(node) & type_names) - {node.name} - known)
        ]
        if not ready:
            raise DataError(
                f"Cyclic IDL type dependencies: {', '.join(node.name for node in types)}"
            )
        for node in ready:
            types.remove(node)
            known.add(node.name)
            ordered.append(node)
    type_ids = {id(node) for node in ordered}
    ordered.extend(node for node in definitions if id(node) not in type_ids)
    return Isa(source=entry.source, start=entry.start, end=entry.end, children=tuple(ordered))
