# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Python access to the RISC-V Unified Database.

The names in ``__all__`` are the stable public API. Other modules are internal and can
change without notice.
"""

from importlib.metadata import PackageNotFoundError, version

from .architecture.configuration import (
    Configuration,
    ConfigurationError,
    ConfigurationKind,
    ExtensionSelection,
    Presence,
)
from .architecture.configured import (
    ArchitectureCheck,
    ArchitectureCheckStatus,
    ArchitectureDiagnostic,
    ArchitectureError,
    ConfiguredArchitecture,
    CsrField,
    QueryPresence,
)
from .architecture.encoding import CsrAddressOverlap, InstructionOverlap, OverlapKind
from .conditions.domains import DomainError, ParameterDomain
from .conditions.expressions import (
    Condition,
    ConditionError,
    EvaluationContext,
    TruthValue,
    parse_condition,
)
from .database.database import (
    Csr,
    Database,
    ExceptionCode,
    Extension,
    Instruction,
    InterruptCode,
    Manual,
    ManualVersion,
    Parameter,
    Profile,
    ProfileFamily,
    ProfileRelease,
    Record,
    RegisterFile,
)
from .database.schema import SchemaError
from .errors import DataError, ObjectNotFoundError, UdbError
from .versions import ExtensionVersion, Version, VersionRequirement

try:
    __version__ = version("riscv-udb")
except PackageNotFoundError:  # pragma: no cover - source tree without metadata
    __version__ = "0+unknown"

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
    "Manual",
    "ManualVersion",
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
