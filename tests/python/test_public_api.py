# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The public API is the ``__all__`` of ``udb``, ``udb.idl``, and ``udb.generators``.

Change it on purpose only.
"""

from __future__ import annotations

import udb
import udb.generators
import udb.idl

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
    assert set(udb.__all__) == UDB_API
    assert all(hasattr(udb, name) for name in udb.__all__)


def test_idl_public_api() -> None:
    assert set(udb.idl.__all__) == IDL_API
    assert all(hasattr(udb.idl, name) for name in udb.idl.__all__)


def test_generators_public_api() -> None:
    assert set(udb.generators.__all__) == GENERATORS_API
    assert all(callable(getattr(udb.generators, name)) for name in udb.generators.__all__)


def test_version_is_a_string() -> None:
    assert isinstance(udb.__version__, str) and udb.__version__
