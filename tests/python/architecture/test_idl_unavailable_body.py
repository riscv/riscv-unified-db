# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Edge cases for explicit coverage without synthetic instruction semantics."""

from dataclasses import FrozenInstanceError

import pytest

from udb import DataError, ResolvedDatabase
from udb.architecture.idl.compile import (
    ArchitectureCompiler,
    ArchitectureTypeCheckResult,
)
from udb.idl.errors import IdlTypeError

from .test_idl_architecture_adapter import _architecture


def _changed_instruction(**changes):
    original = _architecture()
    documents = {path: dict(data) for path, data in original.database.documents.items()}
    instruction = documents["inst/inc.yaml"]
    instruction.pop("operation()")
    instruction.update(changes)
    database = ResolvedDatabase(documents, idl_sources=original.database.idl_sources)
    return ArchitectureCompiler(database.configure(original.configuration))


def test_known_absent_instruction_has_no_attempt_or_coverage_gap():
    result = _changed_instruction(definedBy=False).type_check()
    assert result.complete
    assert result.unavailable == ()
    assert not any(context.startswith("instruction inc/") for context in result.checked)


def test_present_non_string_body_is_diagnostic_not_unavailable():
    result = _changed_instruction(**{"operation()": None}).type_check()
    assert not result.complete
    assert result.unavailable == ()
    assert "instruction inc/RV32" in result.checked
    assert [(item.context, type(item.error)) for item in result.diagnostics] == [
        ("instruction inc/RV32", DataError)
    ]


def test_unavailable_source_is_honest_immutable_record_behavior_reference():
    result = _changed_instruction().type_check()
    assert result.ok
    assert not result.complete
    result.raise_errors()
    unavailable = result.unavailable[0]
    assert unavailable.source == "inst/inc.yaml#/operation()"
    assert unavailable.behavior == "operation()"
    with pytest.raises(FrozenInstanceError):
        unavailable.reason = "fabricated semantics"


def _compiler(*, operation="g = imm;"):
    original = _architecture(operation=operation)
    documents = {path: dict(data) for path, data in original.database.documents.items()}
    missing = dict(documents["inst/inc.yaml"])
    missing["name"] = "missing"
    missing.pop("operation()")
    documents["inst/missing.yaml"] = missing
    database = ResolvedDatabase(documents, idl_sources=original.database.idl_sources)
    return ArchitectureCompiler(database.configure(original.configuration))


def test_absent_operation_is_explicit_unavailable_not_successful_compilation():
    compiler = _compiler()
    with pytest.raises(DataError, match=r"operation"):
        compiler.compile_instruction("missing", effective_xlen=32)
    result = compiler.type_check()
    assert result.ok
    assert not result.complete
    assert not result.diagnostics
    assert "instruction inc/RV32" in result.checked
    assert "instruction missing/RV32" not in result.checked
    assert len(result.unavailable) == 1
    unavailable = result.unavailable[0]
    assert unavailable.context == "instruction missing/RV32"
    assert "inst/missing.yaml" in str(unavailable.source)
    assert "operation()" in unavailable.reason


def test_invalid_present_body_stays_diagnostic_beside_unavailable_source():
    result = _compiler(operation="g = unknown;").type_check()
    assert not result.ok
    assert not result.complete
    assert len(result.unavailable) == 1
    assert [(item.context, type(item.error)) for item in result.diagnostics] == [
        ("instruction inc/RV32", IdlTypeError)
    ]


def test_empty_present_operation_is_checked_not_unavailable():
    result = ArchitectureCompiler(_architecture(operation="")).type_check()
    assert result.ok
    assert result.complete
    assert not result.unavailable
    assert "instruction inc/RV32" in result.checked


def test_existing_result_constructor_keeps_complete_default():
    result = ArchitectureTypeCheckResult(("existing",), ())
    assert result.ok
    assert result.complete
    assert result.unavailable == ()
