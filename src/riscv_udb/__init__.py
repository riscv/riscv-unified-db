# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Python access to the RISC-V Unified Database.

The names in ``__all__`` are the stable public API. Other modules are internal and can
change without notice.
"""

__lazy_modules__ = [
    "riscv_udb._version",
    "riscv_udb.architecture.configuration",
    "riscv_udb.architecture.configured",
    "riscv_udb.architecture.encoding",
    "riscv_udb.conditions.domains",
    "riscv_udb.conditions.expressions",
    "riscv_udb.database.database",
    "riscv_udb.database.schema",
    "riscv_udb.errors",
    "riscv_udb.versions",
]

from riscv_udb._version import __version__
from riscv_udb.architecture.configuration import (
    Configuration,
    ConfigurationError,
    ConfigurationKind,
    ExtensionSelection,
    Presence,
)
from riscv_udb.architecture.configured import (
    ArchitectureCheck,
    ArchitectureCheckStatus,
    ArchitectureDiagnostic,
    ArchitectureError,
    ConfiguredArchitecture,
    CsrField,
    QueryPresence,
)
from riscv_udb.architecture.encoding import CsrAddressOverlap, InstructionOverlap, OverlapKind
from riscv_udb.conditions.domains import DomainError, ParameterDomain
from riscv_udb.conditions.expressions import (
    Condition,
    ConditionError,
    EvaluationContext,
    TruthValue,
    parse_condition,
)
from riscv_udb.database.database import (
    Csr,
    Database,
    ExceptionCode,
    Extension,
    Instruction,
    InterruptCode,
    Parameter,
    Profile,
    ProfileFamily,
    ProfileRelease,
    Record,
    RegisterFile,
)
from riscv_udb.database.schema import SchemaError
from riscv_udb.errors import DataError, ObjectNotFoundError, UdbError
from riscv_udb.versions import ExtensionVersion, Version, VersionRequirement

__all__ = [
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
    "DomainError",
    "EvaluationContext",
    "ExceptionCode",
    "Extension",
    "ExtensionSelection",
    "ExtensionVersion",
    "Instruction",
    "InstructionOverlap",
    "InterruptCode",
    "ObjectNotFoundError",
    "OverlapKind",
    "Parameter",
    "ParameterDomain",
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
    "__version__",
    "parse_condition",
]
