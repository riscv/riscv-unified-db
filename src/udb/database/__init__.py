# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Raw, unconfigured UDB data: records, YAML resolution, schemas, and serialization."""

from .database import (
    Csr,
    Database,
    DatabaseObject,
    Extension,
    Instruction,
    Profile,
    ResolvedDatabase,
)
from .references import DataReference, Reference, ResolvedNode, SchemaReference
from .resolver import YamlResolver, merge_patch
from .schema import SchemaError, SchemaStore
from .serialization import (
    SCHEMAS_BASE_URL,
    dumps_json,
    dumps_yaml,
    write_config,
    write_resolved_database,
    write_resolved_schemas,
)

__all__ = [
    "SCHEMAS_BASE_URL",
    "Csr",
    "DataReference",
    "Database",
    "DatabaseObject",
    "Extension",
    "Instruction",
    "Profile",
    "Reference",
    "ResolvedDatabase",
    "ResolvedNode",
    "SchemaError",
    "SchemaReference",
    "SchemaStore",
    "YamlResolver",
    "dumps_json",
    "dumps_yaml",
    "merge_patch",
    "write_config",
    "write_resolved_database",
    "write_resolved_schemas",
]
