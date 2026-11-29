# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Complete real-data reports compared with reviewed goldens.

Run ``pytest --update-goldens`` to rewrite the goldens after a data change.
"""

import json
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from udb import Configuration, Database
from udb.query_reports import (
    InstructionMatcher,
    ReportBuilder,
    render_extension,
    render_names,
    render_parameter,
)
from udb.query_reports.cli import main
from udb.query_reports.formatting import condition_text

ROOT = Path(__file__).parents[2]
FIXTURES = Path(__file__).parent / "fixtures/query_reports"


@pytest.fixture(scope="module")
def database():
    return Database.bundled().resolve()


@pytest.fixture(scope="module")
def builders(database):
    return {
        name: ReportBuilder(
            database.configure(
                Configuration.from_file(ROOT / "cfgs/mc100-32-full-example.yaml")
                if name == "full"
                else Configuration.builtin(name)
            )
        )
        for name in ("_", "rv32", "rv64", "full")
    }


@pytest.fixture(scope="module")
def matchers(builders):
    return {name: InstructionMatcher(builder.architecture) for name, builder in builders.items()}


def native(name):
    return FIXTURES / f"{name}.stdout.txt"


def test_installed_acceptance_full_config_copy_is_current(golden):
    golden(
        FIXTURES / "native-full-config.yaml",
        (ROOT / "cfgs/mc100-32-full-example.yaml").read_bytes(),
    )


def test_entire_native_model_condition_reports():
    observations = json.loads((FIXTURES / "native-condition-observations.json").read_text())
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


def test_parameter_value_heading_is_schema_not_configured_value(builders, golden):
    report = builders["full"].parameter("MXLEN")
    assert report.has_configured_value and report.configured_value == 32
    golden(native("show-parameter-full-MXLEN"), report.render())


@pytest.mark.parametrize(
    ("config", "fixture"),
    [
        ("_", "list-extensions-all"),
        ("rv32", "list-extensions-rv32"),
        ("full", "list-extensions-full"),
    ],
)
def test_entire_extension_list_order(builders, golden, config, fixture):
    golden(native(fixture), render_names(builders[config].extensions()))


@pytest.mark.parametrize("config", ["_", "full"])
def test_csr_listing_is_catalog_even_when_configured(builders, golden, config):
    golden(
        native("list-csrs-all" if config == "_" else "list-csrs-full"),
        render_names(builders[config].csrs()),
    )


@pytest.mark.parametrize(
    ("extensions", "label"), [(("I",), "I"), (("Sm",), "Sm"), (("NoSuchExtension",), "empty")]
)
def test_entire_parameter_ascii_table(builders, golden, extensions, label):
    golden(native(f"list-parameters-{label}-ascii"), builders["_"].parameters(extensions).render())


@pytest.mark.parametrize("extension", ["I", "Sm"])
@pytest.mark.parametrize("output_format", ["yaml", "json"])
def test_all_parameter_fields_and_order_in_both_serializations(
    builders, golden, extension, output_format
):
    report = builders["_"].parameters([extension])
    loader = json.loads if output_format == "json" else YAML(typ="safe").load
    rendered = report.render(output_format)
    golden(native(f"list-parameters-{extension}-{output_format}"), rendered)
    assert loader(rendered) == report.to_data()
    assert all(list(row) == ["name", "exts", "description"] for row in report.to_data())


@pytest.mark.parametrize(("config", "label"), [("_", "all"), ("full", "full")])
def test_entire_unfiltered_parameter_rows_and_known_value_order(builders, golden, config, label):
    report = builders[config].parameters()
    rendered = report.render("json")
    golden(native(f"list-parameters-{label}-json"), rendered)
    assert json.loads(rendered) == report.to_data()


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
    database = Database.bundled().resolve(overlays=[FIXTURES / "overlay"])
    for label, configuration in [
        ("ambiguous", Configuration.builtin("_")),
        ("rv32", Configuration.builtin("rv32")),
    ]:
        report = InstructionMatcher(database.configure(configuration)).match("13")
        golden(native(f"disasm-custom-{label}"), report.render())
    assert report.results[0].matches[0].name == "addi"


def test_real_module_cli_config_declared_overlay_native_output(capsys):
    assert (
        main(
            [
                "disasm",
                "13",
                "--config",
                str(FIXTURES / "custom.yaml"),
                "--arch-overlay",
                str(FIXTURES),
            ]
        )
        == 0
    )
    streams = capsys.readouterr()
    assert streams.out.encode() == native("disasm-custom-ambiguous").read_bytes()
    assert streams.err == ""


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
