# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Offline JSON Schema MDX generation."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from riscv_udb.database.schema import SchemaStore
from riscv_udb.generators.files import AuthoringPlan, GeneratedFile
from riscv_udb.generators.schemas._input import snapshot, validate_projection
from riscv_udb.generators.schemas._render import PageRenderer, render_index
from riscv_udb.generators.schemas._types import SchemaDocsError

__all__ = [
    "SchemaDocsError",
    "SchemaDocumentation",
    "generate_schema_docs",
]


class SchemaDocumentation:
    """An instance-scoped, validated SchemaStore documentation snapshot."""

    def __init__(self, schemas: SchemaStore | None = None) -> None:
        self._schemas = snapshot(schemas)
        validate_projection(self._schemas)
        self._rendered = {
            name: PageRenderer(name, self._schemas).generate() for name in self._schemas
        }

    @property
    def schema_names(self) -> tuple[str, ...]:
        return tuple(self._schemas)

    def render(self, schema: str) -> str:
        """Return one MDX page with its provenance and formatting."""
        if schema not in self._schemas:
            raise SchemaDocsError(f"unknown documentation schema {schema!r}")
        return self._rendered[schema]

    def plan(self) -> AuthoringPlan:
        """Plan all pages and the index."""
        dependencies = tuple(PurePosixPath("schemas", name) for name in self.schema_names) or (
            PurePosixPath("schemas"),
        )

        def generated(path: PurePosixPath, text: str) -> GeneratedFile:
            return GeneratedFile(path, text.encode("utf-8"), "schema-docs", dependencies, 0o644)

        pages = [name.removesuffix(".json") for name in self.schema_names]
        outputs = [
            generated(PurePosixPath(page + ".mdx"), self.render(name))
            for page, name in zip(pages, self.schema_names, strict=True)
        ]
        outputs.append(generated(PurePosixPath("index.mdx"), render_index(pages)))
        return AuthoringPlan(tuple(outputs))


def generate_schema_docs(
    output_dir: str | Path,
    *,
    schemas: str | Path | None = None,
    check: bool = False,
) -> tuple[PurePosixPath, ...]:
    """Write the schema documentation pages for the documentation site.

    *schemas* is a schema directory. The default is the bundled schemas. Return the relative
    paths that changed. With *check*, write nothing and return the paths that are different.
    """
    store = None if schemas is None else SchemaStore(Path(schemas))
    return SchemaDocumentation(store).plan().apply(Path(output_dir), check=check)
