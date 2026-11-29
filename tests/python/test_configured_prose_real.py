# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Render all configured prose in the real database for a set of configurations.

The goldens are in ``tests/python/data/configured_prose``. Run
``pytest -m slow --update-goldens tests/python/test_configured_prose_real.py`` to rewrite them.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from pathlib import Path

import pytest

from udb import Configuration, Database, ResolvedDatabase
from udb.architecture.configured import ConfiguredArchitecture
from udb.generators.prose import (
    CapturedProse,
    ProseError,
    ProseInputs,
    native_prose_values,
    render_native,
    resolve_all_exception_records,
)

ROOT = Path(__file__).parents[2]
DATA = ROOT / "tests/python/data/configured_prose"
BUILTIN_CONFIGURATIONS = ("_", "rv32", "rv64", "qc_iu", "mc100-32-full-example")
CONFIGURATIONS = BUILTIN_CONFIGURATIONS + tuple(
    sorted(path.stem for path in (DATA / "configs").glob("*.yaml"))
)

pytestmark = pytest.mark.slow


def configuration(name: str) -> Configuration:
    if name in BUILTIN_CONFIGURATIONS:
        return Configuration.from_file(ROOT / "cfgs" / f"{name}.yaml")
    return Configuration.from_file(DATA / "configs" / f"{name}.yaml")


@cache
def database(overlay: str | None = None) -> ResolvedDatabase:
    overlays = (ROOT / "spec/custom/isa" / overlay,) if overlay else ()
    return Database.from_path(ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas").resolve(
        overlays=overlays
    )


def database_for(config: Configuration) -> ResolvedDatabase:
    return database(config.overlay)


def prose_fields(db: ResolvedDatabase) -> list[CapturedProse]:
    """All configured-prose scalars. IDL fields (names that end in ``()``) are not prose."""
    fields = []

    def walk(record, value: object, path: tuple[str | int, ...]) -> None:
        if isinstance(value, str):
            if "{%" in value or "{{" in value:
                fields.append(CapturedProse.from_record(db, record, *path))
        elif isinstance(value, Mapping):
            for key, item in value.items():
                if not (isinstance(key, str) and key.endswith("()")):
                    walk(record, item, (*path, key))
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                walk(record, item, (*path, index))

    for record in db.objects():
        walk(record, record.data, ())
    return sorted(fields, key=field_label)


def field_label(prose: CapturedProse) -> str:
    return prose.source + "#/" + "/".join(str(item) for item in prose.path)


def render(prose: CapturedProse, inputs: ProseInputs) -> str:
    try:
        return render_native(prose, native_prose_values(prose, inputs))
    except ProseError as error:
        return f"ERROR: {error}"


def visible_trailing_space(line: str) -> str:
    """Show trailing spaces as ``·``, so that whitespace fixers do not change the golden."""
    stripped = line.rstrip(" ")
    return stripped + "·" * (len(line) - len(stripped))


def grouped(outputs: dict[str, dict[str, str]]) -> str:
    """Write each field once, with each distinct output and the configurations that give it."""
    lines = []
    for label in sorted({label for values in outputs.values() for label in values}):
        lines.append(f">>> {label}")
        variants: dict[str, list[str]] = {}
        for name in CONFIGURATIONS:
            if label in outputs[name]:
                variants.setdefault(outputs[name][label], []).append(name)
        for text, names in variants.items():
            lines.append(f"--- {', '.join(names)}")
            lines.extend(visible_trailing_space(line) for line in text.rstrip("\n").split("\n"))
    return "\n".join(lines) + "\n"


@cache
def inputs_for(name: str) -> ProseInputs:
    config = configuration(name)
    return ProseInputs.from_database(database_for(config), config)


def test_rendered_prose_matches_golden(golden):
    outputs = {}
    for name in CONFIGURATIONS:
        db = database_for(configuration(name))
        outputs[name] = {
            field_label(prose): render(prose, inputs_for(name)) for prose in prose_fields(db)
        }
    golden(DATA / "rendered.txt", grouped(outputs))


def test_exception_names_match_golden(golden):
    outputs = {}
    for name in CONFIGURATIONS:
        rows = resolve_all_exception_records(database_for(configuration(name)), inputs_for(name))
        outputs[name] = {
            "exception records": "\n".join(
                f"{row['num']} {row['ext'] or '-'} {row['var']} {row['name']}" for row in rows
            )
        }
    golden(DATA / "exception-records.txt", grouped(outputs))


def test_database_has_only_native_prose_syntax():
    fields = prose_fields(database())
    assert fields
    roots = (ROOT / "spec/std/isa", ROOT / "spec/custom/isa")
    legacy_sources = [
        path.relative_to(ROOT).as_posix()
        for root in roots
        for suffix in ("*.yaml", "*.layout")
        for path in root.rglob(suffix)
        if "<%" in path.read_text()
    ]
    assert legacy_sources == []


def test_templated_exception_names_render_from_configuration():
    templates = {
        "Breakpoint": "{% if extensions.C %}Compressed{% else %}Base{% endif %}Breakpoint",
    }
    documents = {}
    for path, source in database().documents.items():
        data = dict(source)
        if data.get("kind") == "exception_code" and data["name"] in templates:
            data["name"] = templates[data["name"]]
            path = f"exception_code/{data['name']}.yaml"
        documents[path] = data
    templated = ResolvedDatabase(documents)

    def names(config_name: str) -> set[str]:
        rows = resolve_all_exception_records(templated, inputs_for(config_name))
        return {row["name"] for row in rows if row["var"] == templates["Breakpoint"]}

    assert inputs_for("h64-mixed-sv57").extension("C")
    assert names("h64-mixed-sv57") == {"CompressedBreakpoint"}
    assert not inputs_for("cache-small").extension("C")
    assert names("cache-small") == {"BaseBreakpoint"}


def test_from_architecture_is_the_declaration_projection():
    config = Configuration.builtin("rv64")
    architecture = ConfiguredArchitecture(database(), config)
    assert ProseInputs.from_architecture(architecture) == ProseInputs.from_database(
        database(), config
    )
