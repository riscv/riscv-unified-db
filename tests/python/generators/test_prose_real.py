# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Render the configured prose in the real database for a set of configurations.

The golden has one field for each way the output varies between the configurations. Run
``pytest -m slow --update-goldens tests/python/generators/test_prose_real.py`` to rewrite it.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import TypeAlias

import pytest

from riscv_udb import Configuration, Database
from riscv_udb.database.database import Record
from riscv_udb.generators.prose import ProseError, ProseRenderer, is_prose, prose_label

ROOT = Path(__file__).parents[3]
DATA = ROOT / "tests/python/generators/data/prose"
BUILTIN_CONFIGURATIONS = ("_", "rv32", "rv64", "qc_iu", "mc100-32-full-example")
CONFIGURATIONS = BUILTIN_CONFIGURATIONS + tuple(
    sorted(path.stem for path in (DATA / "configs").glob("*.yaml"))
)

# One field for each pattern of configuration-dependent output.
SAMPLE = (
    "csr/H/henvcfg.yaml#/fields/CBCFE/description",
    "csr/H/vsatp.yaml#/fields/MODE/description",
    "csr/I/mcounteren.yaml#/description",
    "csr/Zihpm/mhpmcounter10.yaml#/fields/COUNT/description",
    "csr/mcause.yaml#/fields/CODE/description",
    "csr/mcycle.yaml#/fields/COUNT/description",
    "csr/mtval.yaml#/fields/VALUE/description",
    "csr/sepc.yaml#/fields/PC/description",
    "inst/Zalrsc/lr.w.aq.yaml#/description",
    "inst/Zicbom/cbo.clean.yaml#/description",
)

pytestmark = pytest.mark.slow


def configuration(name: str) -> Configuration:
    if name in BUILTIN_CONFIGURATIONS:
        return Configuration.load(ROOT / "cfgs" / f"{name}.yaml")
    return Configuration.load(DATA / "configs" / f"{name}.yaml")


@cache
def database(overlay: str | None = None) -> Database:
    overlays = (ROOT / "spec/custom/isa" / overlay,) if overlay else ()
    return Database.from_path(
        ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas", overlays=overlays
    )


def database_for(config: Configuration) -> Database:
    return database(config.overlay)


Field: TypeAlias = tuple[Record, tuple[str | int, ...]]


def prose_fields(db: Database) -> list[Field]:
    """All configured-prose fields. IDL fields (names that end in ``()``) are not prose."""
    fields = []

    def walk(record: Record, value: object, path: tuple[str | int, ...]) -> None:
        if isinstance(value, str):
            if is_prose(value):
                fields.append((record, path))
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


def field_label(field: Field) -> str:
    record, path = field
    return str(record.path) + "#/" + "/".join(str(item) for item in path)


def render(field: Field, renderer: ProseRenderer) -> str:
    record, path = field
    value: object = record.data
    for item in path:
        value = value[item]  # type: ignore[index]
    try:
        return renderer.render(str(value), prose_label(record, path))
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
def renderer_for(name: str) -> ProseRenderer:
    config = configuration(name)
    return ProseRenderer(database_for(config).configure(config))


@cache
def rendered(name: str) -> dict[str, str]:
    db = database_for(configuration(name))
    return {field_label(field): render(field, renderer_for(name)) for field in prose_fields(db)}


def test_rendered_prose_sample_matches_golden(golden):
    outputs = {}
    for name in CONFIGURATIONS:
        fields = prose_fields(database_for(configuration(name)))
        outputs[name] = {
            field_label(field): render(field, renderer_for(name))
            for field in fields
            if field_label(field) in SAMPLE
        }
    assert all(set(values) == set(SAMPLE) for values in outputs.values())
    golden(DATA / "sample.txt", grouped(outputs))


@pytest.mark.parametrize("name", CONFIGURATIONS)
def test_all_prose_renders_without_template_syntax(name):
    outputs = rendered(name)
    assert outputs
    errors = sorted(label for label, text in outputs.items() if text.startswith("ERROR:"))
    # The cache block operations compare parameters that some configurations do not give.
    assert all(label.startswith("inst/Zicbo") for label in errors)
    for label, text in outputs.items():
        assert not any(marker in text for marker in ("{%", "%}", "{{ ", " }}")), label


def test_database_uses_only_supported_prose_syntax():
    fields = prose_fields(database())
    assert fields
    roots = (ROOT / "spec/std/isa", ROOT / "spec/custom/isa")
    erb_sources = [
        path.relative_to(ROOT).as_posix()
        for root in roots
        for suffix in ("*.yaml", "*.layout")
        for path in root.rglob(suffix)
        if "<%" in path.read_text()
    ]
    assert erb_sources == []
