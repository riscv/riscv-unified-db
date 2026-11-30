# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The public API is the ``__all__`` of ``udb`` and ``udb.idl``. Change it on purpose only."""

from __future__ import annotations

import udb
import udb.idl

UDB_API = {
    "ExceptionCode",
    "InterruptCode",
    "Manual",
    "ManualVersion",
    "Parameter",
    "ProfileFamily",
    "ProfileRelease",
    "RegisterFile",
    "ArchitectureCheck",
    "ArchitectureCheckStatus",
    "ArchitectureDiagnostic",
    "ArchitectureError",
    "Condition",
    "ConditionError",
    "Configuration",
    "ConfigurationError",
    "ConfigurationKind",
    "ConfiguredArchitecture",
    "Csr",
    "CsrAddressOverlap",
    "CsrField",
    "DataError",
    "Database",
    "Record",
    "DomainError",
    "EvaluationContext",
    "Extension",
    "ExtensionSelection",
    "ExtensionVersion",
    "Instruction",
    "InstructionOverlap",
    "ObjectNotFoundError",
    "OverlapKind",
    "ParameterDomain",
    "Presence",
    "Profile",
    "QueryPresence",
    "SchemaError",
    "TruthValue",
    "UdbError",
    "Version",
    "VersionRequirement",
    "__version__",
    "parse_condition",
}

IDL_API = {
    "IdlError",
    "IdlInternalError",
    "IdlSemanticError",
    "IdlSource",
    "IdlSyntaxError",
    "IdlTypeError",
    "IdlValueUnknown",
    "Node",
    "parse",
    "parse_constraint_body",
    "parse_expression",
    "parse_for_loop",
    "parse_function_body",
    "parse_instruction_operation",
    "parse_isa",
}


def test_udb_public_api() -> None:
    assert set(udb.__all__) == UDB_API
    assert all(hasattr(udb, name) for name in udb.__all__)


def test_idl_public_api() -> None:
    assert set(udb.idl.__all__) == IDL_API
    assert all(hasattr(udb.idl, name) for name in udb.idl.__all__)


def test_version_is_a_string() -> None:
    assert isinstance(udb.__version__, str) and udb.__version__
