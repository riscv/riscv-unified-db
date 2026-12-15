# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The JSON Schemas with all references resolved, for publication."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from riscv_udb.database.database import SourceDatabase
from riscv_udb.database.schema import SchemaStore
from riscv_udb.database.serialization import SCHEMAS_BASE_URL, dumps_json
from riscv_udb.errors import DataError
from riscv_udb.generators.files import AuthoringPlan, GeneratedFile


def generate_schema_bundle(
    output_dir: str | Path,
    *,
    schemas: str | Path | None = None,
    check: bool = False,
) -> tuple[PurePosixPath, ...]:
    """Write the JSON Schemas with all references resolved, in versioned directories.

    *schemas* is a schema directory. The default is the bundled schemas. Return the
    relative paths that changed. With *check*, write nothing and return the paths that
    are different.
    """
    root = Path(schemas) if schemas is not None else SourceDatabase.bundled().schemas_root
    if root is None:
        raise DataError("no schema directory")
    resolved = SchemaStore(root).resolved_schemas(base_url=SCHEMAS_BASE_URL)
    outputs = tuple(
        GeneratedFile(
            relative,
            dumps_json(schema, source=relative.as_posix(), sort_keys=False).encode(),
            "schema-bundle",
            (PurePosixPath("schemas", relative.name),),
            0o644,
        )
        for relative, schema in resolved.items()
    )
    return AuthoringPlan(outputs).apply(Path(output_dir), check=check)
