# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path, PurePosixPath

import pytest

from riscv_udb import Configuration, Database
from riscv_udb.errors import AuthoringError
from riscv_udb.generators.extension_docs import (
    DocumentOptions,
    ExtensionDocumentError,
    generate_extension_document,
    render_extension_document,
    select_extensions,
)
from riscv_udb.generators.extension_docs.documents import template
from riscv_udb.generators.extension_docs.model import basename_for

ROOT = Path(__file__).parents[3]


@pytest.fixture(scope="module")
def database():
    return Database.from_path(ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas")


@pytest.fixture(scope="module")
def architecture(database):
    return database.configure(Configuration.load("_"))


@pytest.mark.parametrize("selector", ["Zba", "Zba@latest", "Zba@1", "Zba@>=1", "Zba@~>1"])
def test_all_supported_selectors_use_existing_version_matching(architecture, selector):
    (selection,) = select_extensions(architecture, [selector])
    assert selection.name == "Zba"
    assert [v.canonical for v in selection.versions] == ["1.0.0"]


@pytest.mark.parametrize("selector", ["Zba@", "Zba@2", "Zba@bogus", "../Zba", "Zba@>=2"])
def test_bad_selectors_are_explicit_errors(architecture, selector):
    with pytest.raises(ExtensionDocumentError):
        select_extensions(architecture, [selector])


@pytest.mark.parametrize("name", ["", ".", "..", "../out", "a/b", "a\\b", "a\nb"])
def test_output_basename_cannot_escape_directory(architecture, name):
    selections = select_extensions(architecture, ["Zba"])
    with pytest.raises(ExtensionDocumentError):
        basename_for(selections, DocumentOptions(basename=name))


def test_default_basename_preserves_exact_original_selector(architecture):
    selections = select_extensions(architecture, ["Zba@latest"])
    assert basename_for(selections, DocumentOptions()) == "Zba@latest"
    assert basename_for(selections, DocumentOptions(basename="custom")) == "custom"


def test_source_output_symlink_never_overwrites_caller_input(architecture, tmp_path):
    original = tmp_path / "original.adoc"
    original.write_text("Caller input\n")
    output = tmp_path / "out"
    output.mkdir()
    (output / "Zba.adoc").symlink_to(original)
    with pytest.raises(AuthoringError, match="symlink"):
        generate_extension_document(architecture, ["Zba"], output)
    assert original.read_text() == "Caller input\n"


def test_partial_rv64_latest_generates_complete_source_with_configured_idl(database):
    architecture = database.configure(Configuration.load("rv64"))
    text = render_extension_document(
        architecture, ["Zba@latest"], options=DocumentOptions(revision="explicit")
    )
    assert "[#udb-extension-Zba]" in text
    assert "Operation::" in text and "== IDL Functions" in text
    assert ":revnumber: 1.0.0" in text
    assert "<%=" not in text and "%%UDB_DOC_LINK%" not in text


def test_unknown_template_is_not_an_input_path():
    with pytest.raises(ExtensionDocumentError):
        template("../../anything")


def test_source_generation_never_starts_a_process_or_reopens_sources(
    architecture, monkeypatch, tmp_path
):
    def forbidden(*args, **kwargs):
        raise AssertionError("source generation attempted external runtime/source access")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(Database, "from_path", forbidden)
    paths = generate_extension_document(
        architecture, ["Zba"], tmp_path / "outputs", basename="result"
    )
    assert PurePosixPath("result.adoc") in paths
    target = tmp_path / "outputs/result.adoc"
    assert target.read_bytes().endswith(b"\n")
    assert b"\r" not in target.read_bytes()
    assert "Operation::" in target.read_text()


def test_all_instruction_detail_links_have_anchors(architecture):
    text = render_extension_document(architecture, ["Zba"])
    instructions = set(re.findall(r"^\[#udb-insn-([^\]]+)\]$", text, re.MULTILINE))
    assert len(instructions) == 9
    for name in instructions:
        assert f"xref:#udb-insn-{name}[" in text


def test_native_csr_content(database):
    arch = database.configure(Configuration.load("_"))
    text = render_extension_document(arch, ["Zicsr"])
    assert "{%" not in text and "%%UDB_DOC_LINK" not in text
    assert "== Software read" in text
    assert "== Field Summary" in text and "Reset value::" in text
    assert "[wavedrom," in text and "=== mtval_for" in text


def test_field_summary_flag_never_evaluates_excluded_descriptions(architecture):
    from riscv_udb.generators.extension_docs.compiler import DocumentCompiler
    from riscv_udb.generators.extension_docs.csrs import CsrSections
    from riscv_udb.generators.extension_docs.model import SelectionQueries

    class Renderer:
        def render(self, text, label):
            assert not re.search(r"#/fields/.*/description$", label)
            return text

    sections = CsrSections(
        architecture,
        DocumentCompiler(architecture),
        SelectionQueries(architecture),
        DocumentOptions(include_csr_field_descriptions=False, prose=Renderer()),
    )
    text = sections.render(architecture.database.csr("fcsr"))
    assert "== Field Summary" in text and "UNDEFINED_LEGAL" in text
    assert "== Fields" not in text and "Description::" not in text
    assert "[[udb-csrfield-fcsr-FRM]]FRM" in text


def _csr_sections(architecture):
    from riscv_udb.generators.extension_docs.compiler import DocumentCompiler
    from riscv_udb.generators.extension_docs.csrs import CsrSections
    from riscv_udb.generators.extension_docs.model import SelectionQueries

    return CsrSections(
        architecture,
        DocumentCompiler(architecture),
        SelectionQueries(architecture),
        DocumentOptions(),
    )


@pytest.mark.parametrize(
    ("name", "field"),
    [
        ("mepc", "CSR[misa].MXL"),
        ("sepc", "CSR[mstatus].SXL"),
        ("vsepc", "CSR[hstatus].VSXL"),
    ],
)
def test_dynamic_csr_length_uses_the_mxl_encoding(architecture, name, field):
    # Every XL field uses the misa.MXL encoding: 1 is XLEN 32 and 2 is XLEN 64.
    sections = _csr_sections(architecture)
    csr = architecture.database.csr(name)
    assert sections.length_condition(csr, 32) == f"{field} == 1"
    assert sections.length_condition(csr, 64) == f"{field} == 2"


def test_dynamic_field_location_uses_the_mxl_encoding(architecture):
    sections = _csr_sections(architecture)
    csr = architecture.database.csr("mstatus")
    field = next(item for item in sections.descriptors["mstatus"].fields if item.name == "SD")
    assert sections.dynamic_location(csr, field)
    assert sections.location_pretty(csr, field) == (
        "* 31 when CSR[misa].MXL == 1\n* 63 when CSR[misa].MXL == 2\n"
    )


def test_absent_native_operation_is_not_replaced_with_a_placeholder(architecture):
    from riscv_udb.generators.extension_docs.compiler import DocumentCompiler
    from riscv_udb.generators.extension_docs.instructions import InstructionSections
    from riscv_udb.generators.extension_docs.model import SelectionQueries

    instruction = next(
        item for item in architecture.database.instructions if item.data.get("operation()") is None
    )
    sections = InstructionSections(
        architecture,
        DocumentCompiler(architecture),
        select_extensions(architecture, ["Zicsr"]),
        SelectionQueries(architecture),
        DocumentOptions(),
    )
    text = sections.render(instruction)
    assert "TODO" not in text and "not implemented" not in text
    assert "Operation::" not in text


def test_parameters_use_global_model_records_and_complete_schemas(architecture):
    from riscv_udb.generators.extension_docs.model import SelectionQueries
    from riscv_udb.generators.extension_docs.parameters import (
        parameters_for,
        render_parameter,
    )

    queries = SelectionQueries(architecture)
    selection = select_extensions(architecture, ["Sm"])[0]
    records = parameters_for(selection, queries)
    mxlen = next(record for record in records if record.name == "MXLEN")
    text = render_parameter(mxlen, queries, DocumentOptions())
    assert "[#udb-param-MXLEN]" in text and "Requirements::" in text
    assert mxlen.data["requirements"]["idl()"].strip() in text
    schema_text = re.search(r"\[source,json\]\n----\n(.*?)\n----", text, re.DOTALL)[1]
    assert json.loads(schema_text) == {"type": "integer", "enum": [32, 64]}
    nested = next(record for record in records if record.data["schema"].get("items"))
    nested_text = render_parameter(nested, queries, DocumentOptions())
    schema = json.loads(re.search(r"\[source,json\]\n----\n(.*?)\n----", nested_text, re.DOTALL)[1])
    assert schema == json.loads(json.dumps(dict(nested.data["schema"]), default=dict))
    assert isinstance(schema["items"], (dict, list))


def test_pdf_uses_the_document_company_theme(architecture, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "riscv_udb.generators.extension_docs.pdf.render_extension_pdf",
        lambda source, output, **options: calls.append((source, output, options)),
    )
    changed = generate_extension_document(architecture, ["Zba"], tmp_path, pdf=True)
    assert PurePosixPath("Zba.pdf") in changed
    ((source, output, options),) = calls
    assert (source, output) == (tmp_path / "Zba.adoc", tmp_path / "Zba.pdf")
    assert options["theme"] == "riscv"
    with pytest.raises(ExtensionDocumentError, match="cannot be checked"):
        generate_extension_document(architecture, ["Zba"], tmp_path, pdf=True, check=True)
