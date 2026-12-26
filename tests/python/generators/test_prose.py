# SPDX-License-Identifier: BSD-3-Clause-Clear
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.

from __future__ import annotations

from pathlib import Path

import pytest

from riscv_udb import Configuration, Database
from riscv_udb.errors import DataError, LayoutError
from riscv_udb.generators import layouts
from riscv_udb.generators.prose import UNKNOWN, ProseError, ProseRenderer, is_prose, prose_label


def partial(name: str, params: dict | None = None, **extra) -> Configuration:
    return Configuration(
        {
            "$schema": "config_schema.json#",
            "kind": "architecture configuration",
            "name": name,
            "type": "partially configured",
            "description": "prose test",
            "mandatory_extensions": [],
            "params": params or {},
            **extra,
        }
    )


@pytest.fixture(scope="module")
def database() -> Database:
    return Database.bundled()


@pytest.fixture(scope="module")
def unconfigured(database) -> ProseRenderer:
    return ProseRenderer(database.configure("_"))


@pytest.fixture(scope="module")
def rv64(database) -> ProseRenderer:
    return ProseRenderer(database.configure("rv64"))


def test_is_prose():
    assert is_prose("{{ params.MXLEN }}") and is_prose("{% if x %}{% endif %}")
    assert not is_prose("plain text")


def test_prose_label_names_the_field(database):
    label = prose_label(database.csr("mstatus"), ("description",))
    assert label.startswith("csr/") and label.endswith("#/description")


def test_render_supports_if_and_for(rv64):
    text = "{% if extensions.I %}I{% else %}no I{% endif %}:{{ params.MXLEN }}"
    assert rv64.render(text, "test") == "I:64"


@pytest.mark.parametrize(
    "text",
    [
        "<% if ext?(:H) %>H<% end %>{{ x(",
        "{{ __import__('os') }}",
        "{% if extensions.H %}{{ params.__class__ }}{% endif %}",
        "{{ [1, 2] }}",
    ],
)
def test_render_rejects_unsupported_expressions(unconfigured, text):
    with pytest.raises((LayoutError, ProseError)):
        unconfigured.render(text, "test")


def test_parameters_are_known_unknown_or_unavailable(unconfigured, rv64):
    assert rv64.parameter("MXLEN") == 64
    assert unconfigured.parameter("MXLEN") is UNKNOWN
    with pytest.raises(ProseError, match="NO_SUCH_PARAMETER is unavailable"):
        rv64.render("{{ params.NO_SUCH_PARAMETER }}", "inst/x.yaml#/description")


def test_code_rows_sort_by_number(rv64, database):
    rows = rv64.render("{% for row in exception_code_rows %}{{ row }}\n{% endfor %}", "test")
    numbers = [int(row.split()[1]) for row in rows.splitlines()]
    assert numbers == sorted(numbers) and numbers
    first = min(database.exception_codes, key=lambda code: code.number)
    assert rows.splitlines()[0] == f"! {first.number} ! {first.name}"
    interrupts = rv64.render("{% for row in interrupt_code_rows %}{{ row }}\n{% endfor %}", "test")
    assert interrupts.startswith("! ")


def test_extension_queries(database):
    renderer = ProseRenderer(database.configure("rv64"))
    expected = renderer.extension("S", "> 1.9.1")
    text = "{% if extension_queries.S_gt_1_9_1 %}new{% else %}old{% endif %}"
    assert renderer.render(text, "test") == ("new" if expected else "old")


def test_derived_values(database):
    params = {"MXLEN": 64, "CACHE_BLOCK_SIZE": 64, "PMP_GRANULARITY": 6, "PMA_GRANULARITY": 7}
    renderer = ProseRenderer(database.configure(partial("derived", params)))
    text = (
        "{{ derived.va_size }}:"
        "{% if not derived.cache_block_spans_regions %}fits{% endif %}:"
        "{% if derived.has_xlen_32 %}32{% endif %}"
    )
    assert renderer.render(text, "test") == "39:fits:32"


def test_unknown_cache_parameters_span_regions(database):
    renderer = ProseRenderer(database.configure(partial("unknown", {"PMP_GRANULARITY": 12})))
    text = "{% if derived.cache_block_spans_regions %}spans{% endif %}"
    assert renderer.render(text, "test") == "spans"


def test_derived_values_need_integers(database):
    params = {"CACHE_BLOCK_SIZE": True, "PMP_GRANULARITY": 2, "PMA_GRANULARITY": 2}
    renderer = ProseRenderer(database.configure(partial("bad", params)))
    with pytest.raises(ProseError, match="CACHE_BLOCK_SIZE must be an integer"):
        renderer.render(
            "{% if derived.cache_block_spans_regions %}x{% endif %}", "csr/x.yaml#/description"
        )


def test_inactive_branches_are_not_evaluated(database):
    renderer = ProseRenderer(database.configure(partial("lazy", {"CACHE_BLOCK_SIZE": True})))
    text = "{% if extensions.NoSuchExtension %}{{ derived.cache_block_spans_regions }}{% endif %}ok"
    assert renderer.render(text, "test") == "ok"


def test_restricted_partial_configuration_is_rejected(database):
    configuration = partial("restricted", prohibited_extensions=[{"name": "H"}])
    with pytest.raises(DataError, match="prose needs a partial configuration"):
        ProseRenderer(database.configure(configuration))


def test_profile_requirements_do_not_block_prose(database):
    renderer = ProseRenderer(database.configure("RVA23S64"))
    assert renderer.render("{% if extensions.Sstc %}Sstc{% endif %}", "test") == "Sstc"


def test_requirements_can_make_an_extension_mandatory(database):
    configuration = partial("needs_h", requirements={"extension": {"name": "H"}})
    renderer = ProseRenderer(database.configure(configuration))
    assert renderer.extension("H") and renderer.extension("H", ">= 1.0")
    assert not renderer.extension("V")
    assert renderer.render("{% if extensions.H %}H{% endif %}", "test") == "H"


def test_requirements_can_rule_records_out(database):
    configuration = partial("no_h", requirements={"not": {"extension": {"name": "H"}}})
    renderer = ProseRenderer(database.configure(configuration))
    rows = "{% for row in exception_code_rows %}{{ row }}\n{% endfor %}"
    assert not renderer.extension("H") and not renderer.parameter_can_exist("VSXLEN")
    assert "VirtualInstruction" not in renderer.render(rows, "test")
    assert "VirtualInstruction" in ProseRenderer(database.configure(partial("any"))).render(
        rows, "test"
    )


def test_layout_authoring_can_quote_prose_tags(database):
    authoring = (
        'before\n{{ "{%- if extensions.H -%}" }}\nH\n'
        '{{ "{%- endif -%}" }}\n{{ "{{ params.MXLEN }}" }}\nafter\n'
    )
    generated = layouts._render_template(authoring, Path("csr/prose.layout"), {})
    assert generated == (
        "before\n{%- if extensions.H -%}\nH\n{%- endif -%}\n{{ params.MXLEN }}\nafter\n"
    )
    rv64 = ProseRenderer(database.configure("rv64"))
    assert rv64.render(generated, "test") == "before\n64\nafter\n"
