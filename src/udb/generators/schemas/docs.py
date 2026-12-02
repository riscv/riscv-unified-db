# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Offline, independently versioned JSON Schema MDX generation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from udb.database.schema import SchemaStore
from udb.database.serialization import dumps_json
from udb.generators.files import AuthoringPlan, GeneratedFile
from udb.generators.schemas._input import ProjectionNotice, snapshot, validate_projection
from udb.generators.schemas._render import PageRenderer, render_index
from udb.generators.schemas._types import SchemaDocsError
from udb.generators.schemas._usage import ProjectionUsage

__all__ = [
    "ProjectionNotice",
    "SchemaDocsError",
    "SchemaDocumentation",
    "SchemaDocumentationPlan",
    "generate_schema_docs",
]


@dataclass(frozen=True)
class SchemaDocumentationPlan:
    """Validated outputs plus disclosed presentation limits."""

    authoring: AuthoringPlan
    notices: tuple[ProjectionNotice, ...]
    current_pages: tuple[PurePosixPath, ...]
    history_pages: frozenset[PurePosixPath]

    @property
    def outputs(self) -> tuple[GeneratedFile, ...]:
        return self.authoring.outputs

    def apply(
        self,
        output: str | Path,
        *,
        check: bool = False,
        replace_current: bool = False,
    ) -> tuple[PurePosixPath, ...]:
        """Publish atomically or return drift, protecting existing versioned pages."""
        root = Path(output)
        if root.is_symlink():
            raise SchemaDocsError(f"schema documentation output contains a symlink: {root}")
        current = set(self.current_pages)
        actual_history = {
            PurePosixPath(version, name + ".mdx")
            for version, names in _historical_pages(root).items()
            for name in names
        }
        if actual_history - current != self.history_pages - current:
            raise SchemaDocsError("schema history changed after planning; create a new plan")
        drift = self.authoring.apply(root, check=True)
        if check:
            return drift
        conflicts = [
            path
            for path in drift
            if (
                path.suffix in (".md", ".mdx")
                and path != PurePosixPath("index.mdx")
                and (root / path).exists()
                and (not replace_current or path not in self.current_pages)
            )
        ]
        if conflicts:
            raise SchemaDocsError(
                "existing versioned schema pages are immutable; differing paths: "
                + ", ".join(path.as_posix() for path in conflicts)
            )
        return self.authoring.apply(root)


class SchemaDocumentation:
    """An instance-scoped, validated SchemaStore documentation snapshot."""

    def __init__(self, schemas: SchemaStore | None = None) -> None:
        self._schemas = snapshot(schemas)
        notices = list(validate_projection(self._schemas))
        usage = ProjectionUsage(self._schemas)
        self._rendered = {
            name: PageRenderer(name, self._schemas, usage).generate() for name in self._schemas
        }
        recorded = {(notice.schema, notice.pointer, notice.keyword) for notice in notices}
        for omission in usage.omissions():
            if omission[:3] not in recorded:
                notices.append(ProjectionNotice(*omission))
        self.notices = tuple(notices)

    @property
    def schema_names(self) -> tuple[str, ...]:
        return tuple(self._schemas)

    def render(self, schema: str) -> str:
        """Return one MDX page with its provenance and formatting."""
        if schema not in self._schemas:
            raise SchemaDocsError(f"unknown documentation schema {schema!r}")
        return self._rendered[schema]

    def plan(self, output: str | Path) -> SchemaDocumentationPlan:
        """Plan all pages, the version categories, and the index for *output*."""
        dependencies = tuple(PurePosixPath("schemas", name) for name in self.schema_names) or (
            PurePosixPath("schemas"),
        )

        def generated(path: PurePosixPath, text: str) -> GeneratedFile:
            return GeneratedFile(path, text.encode("utf-8"), "schema-docs", dependencies, 0o644)

        pages = _historical_pages(Path(output))
        history_pages = frozenset(
            PurePosixPath(version, name + ".mdx")
            for version, names in pages.items()
            for name in names
        )
        outputs = []
        current_pages = []
        for name in self.schema_names:
            version = self._schemas[name]["$id"]
            path = PurePosixPath(version, name.removesuffix(".json") + ".mdx")
            current_pages.append(path)
            outputs.append(generated(path, self.render(name)))
            pages.setdefault(version, set()).add(name.removesuffix(".json"))
        current = {path.stem: path.parts[0] for path in current_pages}
        versions = sorted({path.parts[0] for path in current_pages}, reverse=True)
        for position, version in enumerate(versions, 1):
            # The site sidebar shows the pages named in "current" first, and the others as
            # older versions (schemaSidebar in website/docusaurus.config.ts).
            category = {
                "label": version,
                "position": position,
                "collapsible": True,
                "collapsed": True,
                "customProps": {
                    "current": sorted(name for name, at in current.items() if at == version)
                },
            }
            path = PurePosixPath(version, "_category_.json")
            outputs.append(generated(path, dumps_json(category, sort_keys=False)))
        outputs.append(generated(PurePosixPath("index.mdx"), render_index(pages, current)))
        return SchemaDocumentationPlan(
            AuthoringPlan(tuple(outputs)), self.notices, tuple(current_pages), history_pages
        )


def _historical_pages(root: Path) -> dict[str, set[str]]:
    if root.is_symlink():
        raise SchemaDocsError(f"schema documentation output contains a symlink: {root}")
    if not root.exists():
        return {}
    if not root.is_dir():
        raise SchemaDocsError(f"schema documentation output must be a real directory: {root}")
    pages = {}
    for version in sorted(root.iterdir()):
        if re.fullmatch(r"v\d+(\.\d+)*", version.name) is None:
            continue
        if version.is_symlink():
            raise SchemaDocsError(f"schema history contains a symlink: {version}")
        if not version.is_dir():
            continue
        names = set()
        for page in sorted(version.glob("*.mdx")):
            if page.name.startswith("."):
                continue
            if page.is_symlink() or not page.is_file():
                raise SchemaDocsError(f"schema history contains an unsafe page: {page}")
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", page.stem) is None:
                raise SchemaDocsError(f"unsupported historical schema page name: {page}")
            names.add(page.stem)
        pages[version.name] = names
    return pages


def generate_schema_docs(
    output_dir: str | Path,
    *,
    schemas: str | Path | None = None,
    replace_current: bool = False,
    check: bool = False,
) -> tuple[PurePosixPath, ...]:
    """Write the schema documentation pages for the documentation site.

    *schemas* is a schema directory. The default is the bundled schemas. Pages of older
    schema versions do not change. With *replace_current*, the pages of the current
    versions are written again. Return the relative paths that changed. With *check*,
    write nothing and return the paths that are different.
    """
    store = None if schemas is None else SchemaStore(Path(schemas))
    plan = SchemaDocumentation(store).plan(output_dir)
    return plan.apply(output_dir, check=check, replace_current=replace_current)
