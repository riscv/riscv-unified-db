# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Query report rules on real data, and format goldens on small real slices.

Run ``pytest --update-goldens`` to rewrite the goldens after a data change.
"""

import json
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from riscv_udb import Configuration, Database
from riscv_udb.cli.reports import (
    InstructionMatcher,
    ReportBuilder,
    render_csr,
    render_extension,
    render_names,
    render_parameter,
)
from riscv_udb.cli.reports.formatting import condition_text

ROOT = Path(__file__).parents[3]
FIXTURES = Path(__file__).parent / "data/query_reports"


@pytest.fixture(scope="module")
def database():
    return Database.bundled()


@pytest.fixture(scope="module")
def builders(database):
    return {
        name: ReportBuilder(
            database.configure(
                Configuration.load(ROOT / "cfgs/mc100-32-full-example.yaml")
                if name == "full"
                else Configuration.load(name)
            )
        )
        for name in ("_", "rv32", "rv64", "full")
    }


@pytest.fixture(scope="module")
def matchers(builders):
    return {name: InstructionMatcher(builder.architecture) for name, builder in builders.items()}


def native(name):
    return FIXTURES / f"{name}.stdout.txt"


def test_entire_native_model_condition_reports():
    observations = json.loads((FIXTURES / "condition-observations.json").read_text())
    assert len(observations) == 13
    for observation in observations:
        assert condition_text(observation["raw"]) == observation["text"]
        assert condition_text(observation["raw"], pretty=True) == observation["pretty"]


@pytest.mark.parametrize("name", ["I", "Zicsr", "C", "missing"])
def test_entire_extension_human_report(builders, golden, name):
    lookup = "NoSuchExtension" if name == "missing" else name
    golden(
        native(f"show-extension-{name}"), render_extension(builders["_"].extension(lookup), lookup)
    )


@pytest.mark.parametrize("name", ["MXLEN", "SXLEN", "ARCH_ID_VALUE", "NUM_PMP_ENTRIES", "missing"])
def test_entire_parameter_human_report(builders, golden, name):
    lookup = "NO_SUCH_PARAMETER" if name == "missing" else name
    golden(
        native(f"show-parameter-{name}"), render_parameter(builders["_"].parameter(lookup), lookup)
    )


@pytest.mark.parametrize("name", ["mstatus", "vsstatus", "missing"])
def test_entire_csr_human_report(builders, golden, name):
    lookup = "no_such_csr" if name == "missing" else name
    golden(native(f"show-csr-{name}"), render_csr(builders["rv64"].csr(lookup), lookup))


def test_csr_field_presence_follows_configuration(builders):
    fields = {row.name: row.presence for row in builders["rv32"].csr("mstatus").fields}
    # SXL exists only when XLEN is 64, so a 32-bit configuration drops it.
    assert fields["SXL"] == "absent"
    # mstatus is 64 bits wide on every XLEN; RV32 reaches MDT through mstatush.
    assert fields["MDT"] == "possible"
    assert fields["MPP"] == "mandatory"


def test_parameter_value_heading_is_schema_not_configured_value(builders, golden):
    report = builders["full"].parameter("MXLEN")
    assert report.has_configured_value and report.configured_value == 32
    golden(native("show-parameter-full-MXLEN"), report.render())


def _catalog(records):
    return [record.name for record in sorted(records, key=lambda record: record.path.as_posix())]


@pytest.mark.parametrize("config", ["_", "rv32"])
def test_extension_list_is_possible_extensions_in_catalog_order(builders, config):
    architecture = builders[config].architecture
    possible = {record.name for record in architecture.possible_extensions}
    names = builders[config].extensions()
    assert list(names) == [
        name for name in _catalog(builders[config].database.extensions) if name in possible
    ]
    assert {"I", "M", "Zicsr"} <= set(names)


def test_rv32_extension_list_omits_rv64_only_extensions(builders):
    assert "Smmpm" in builders["_"].extensions()
    assert "Smmpm" not in builders["rv32"].extensions()


def test_full_extension_list_puts_explicit_extensions_first(builders):
    architecture = builders["full"].architecture
    possible = {record.name for record in architecture.possible_extensions}
    explicit = [
        entry.name for entry in architecture.configuration.extensions if entry.name in possible
    ]
    names = builders["full"].extensions()
    assert explicit and list(names[: len(explicit)]) == explicit
    assert len(set(names)) == len(names)
    assert set(names) == possible


def test_render_names_writes_one_name_per_line():
    assert render_names(("I", "Zicsr")) == "I\nZicsr\n"
    assert render_names(()) == ""


@pytest.mark.parametrize("config", ["_", "full"])
def test_csr_listing_is_catalog_even_when_configured(builders, config):
    names = builders[config].csrs()
    assert list(names) == _catalog(builders[config].database.csrs)
    assert "mstatus" in names


@pytest.mark.parametrize(
    ("extensions", "label"), [(("Zicbom",), "Zicbom"), (("NoSuchExtension",), "empty")]
)
def test_entire_parameter_ascii_table(builders, golden, extensions, label):
    golden(native(f"list-parameters-{label}-ascii"), builders["_"].parameters(extensions).render())


@pytest.mark.parametrize("output_format", ["yaml", "json"])
def test_all_parameter_fields_and_order_in_both_serializations(builders, golden, output_format):
    extension = "Zicbom"
    report = builders["_"].parameters([extension])
    loader = json.loads if output_format == "json" else YAML(typ="safe").load
    rendered = report.render(output_format)
    golden(native(f"list-parameters-{extension}-{output_format}"), rendered)
    assert loader(rendered) == report.to_data()
    assert all(list(row) == ["name", "exts", "description"] for row in report.to_data())


def test_extension_parameter_rows_are_sorted_by_name(builders):
    names = [row.name for row in builders["_"].parameters(["Sm"]).rows]
    assert names == sorted(names)
    assert "MXLEN" in names


@pytest.mark.parametrize("config", ["_", "full"])
def test_unfiltered_parameter_rows_put_known_values_first(builders, config):
    builder = builders[config]
    architecture = builder.architecture
    known = [
        name
        for name in architecture.configuration.params
        if any(record.name == name for record in builder.database.parameters)
    ]
    expected = known + _catalog(architecture.parameters_without_values)
    report = builder.parameters()
    assert [row.name for row in report.rows] == expected
    assert len(expected) == len(set(expected))
    data = json.loads(report.render("json"))
    assert data == report.to_data()
    assert all(list(row) == ["name", "exts", "description"] for row in data)
    assert all(isinstance(value, str) for row in data for value in row.values())


def test_show_parameter_preserves_source_descriptions(builders, database):
    for parameter in builders["_"].database.objects("parameter"):
        report = builders["_"].parameter(parameter.name)
        assert report.description == database.get("parameter", parameter.name)["description"]


@pytest.mark.parametrize(
    ("name", "encoding", "config"),
    [
        ("addi", "fff10093", "_"),
        ("compressed", "0001", "_"),
        ("xlen-dependent", "2081", "_"),
        ("rv64-only", "00003003", "_"),
        ("illegal", "ffffffff", "_"),
        ("zero", "0", "_"),
        ("overwide", "100000013", "_"),
        ("rv32", "00003003", "rv32"),
        ("rv64", "00003003", "rv64"),
        ("full-catalog", "00003003", "full"),
    ],
)
def test_entire_fixed_bit_disassembly_corpus(matchers, golden, name, encoding, config):
    golden(native(f"disasm-{name}"), matchers[config].match(encoding).render())


def test_custom_overlay_ambiguity_and_rv32_structural_filter(golden):
    database = Database.bundled(overlays=[FIXTURES / "overlay"])
    for label, configuration in [
        ("ambiguous", Configuration.load("_")),
        ("rv32", Configuration.load("rv32")),
    ]:
        report = InstructionMatcher(database.configure(configuration)).match("13")
        golden(native(f"disasm-custom-{label}"), report.render())
    assert report.results[0].matches[0].name == "addi"


def test_cli_config_declared_overlay_output():
    from typer.testing import CliRunner

    from riscv_udb.cli import app

    result = CliRunner().invoke(
        app,
        [
            "--overlay",
            str(FIXTURES / "overlay"),
            "inspect",
            "encoding",
            "13",
            "--config",
            str(FIXTURES / "custom.yaml"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert result.stdout.encode() == native("disasm-custom-ambiguous").read_bytes()


def test_real_addi_variable_extraction_and_compressed_descriptor_width(matchers):
    match = matchers["_"].match("fff10093", width=32).results[0].matches[0]
    assert match.name == "addi"
    assert [
        (field.name, field.encoded_value, field.value, field.width) for field in match.variables
    ] == [
        ("imm", 4095, -1, 12),
        ("xs1", 2, 2, 5),
        ("xd", 1, 1, 5),
    ]
    report = matchers["_"].match("0001", width=16)
    assert report.results[0].ambiguous
    assert [(match.name, match.length) for match in report.results[0].matches] == [
        ("c.addi", 16),
        ("c.nop", 16),
    ]
    assert matchers["_"].match("0001", width=32).results[0].illegal


def test_possible_filter_changes_catalog_selection_without_changing_legacy_default(matchers):
    assert [item.name for item in matchers["full"].match("00003003").results[0].matches] == ["ld"]
    # The full RV32 fixture omits Zilsd; ld is still in the legacy catalog
    # but cannot be selected as an instruction of that configured processor.
    assert matchers["full"].match("00003003", selection="possible").results[0].illegal
    assert [
        item.name for item in matchers["full"].match("13", selection="mandatory").results[0].matches
    ] == ["addi"]


def test_all_271_parameter_detail_shapes_are_supported(builders):
    builder = builders["_"]
    for parameter in builder.database.objects("parameter"):
        report = builder.parameter(parameter.name)
        assert report.name == parameter.name
        assert isinstance(report.description, str)
        assert isinstance(report.schema_description, str)
        assert report.render().startswith(parameter.name + "\n\n")
