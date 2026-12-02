# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The public API is the ``__all__`` of ``udb``, ``riscv_udb.idl``, and ``riscv_udb.generators``.

Change it on purpose only.
"""

from __future__ import annotations

import riscv_udb
import riscv_udb.generators
import riscv_udb.idl

UDB_API = {
    "__version__",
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
    "Database",
    "DataError",
    "DomainError",
    "EvaluationContext",
    "ExceptionCode",
    "Extension",
    "ExtensionSelection",
    "ExtensionVersion",
    "Instruction",
    "InstructionOverlap",
    "InterruptCode",
    "Manual",
    "ManualVersion",
    "ObjectNotFoundError",
    "OverlapKind",
    "Parameter",
    "ParameterDomain",
    "parse_condition",
    "Presence",
    "Profile",
    "ProfileFamily",
    "ProfileRelease",
    "QueryPresence",
    "Record",
    "RegisterFile",
    "SchemaError",
    "TruthValue",
    "UdbError",
    "Version",
    "VersionRequirement",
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


GENERATORS_API = {
    "generate_config_header",
    "generate_cpp_hart",
    "generate_encoding",
    "generate_extension_document",
    "generate_instruction_table",
    "generate_profile_configs",
    "generate_schema_bundle",
    "generate_schema_docs",
}


def test_udb_public_api() -> None:
    assert set(riscv_udb.__all__) == UDB_API
    assert all(hasattr(riscv_udb, name) for name in riscv_udb.__all__)


def test_idl_public_api() -> None:
    assert set(riscv_udb.idl.__all__) == IDL_API
    assert all(hasattr(riscv_udb.idl, name) for name in riscv_udb.idl.__all__)


def test_generators_public_api() -> None:
    assert set(riscv_udb.generators.__all__) == GENERATORS_API
    assert all(
        callable(getattr(riscv_udb.generators, name)) for name in riscv_udb.generators.__all__
    )


def test_version_is_a_string() -> None:
    assert isinstance(riscv_udb.__version__, str) and riscv_udb.__version__
