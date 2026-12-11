# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Additional owned regressions for the independent adapter review."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from riscv_udb import Configuration, Database, DataError
from riscv_udb.architecture.compiler.compile import (
    ArchitectureCompiler,
    ArchitectureTypeCheckResult,
)
from riscv_udb.architecture.compiler.environment import possible_xlens
from riscv_udb.idl.errors import IdlTypeError, IdlValueUnknown
from riscv_udb.idl.parser import parse_function_body
from riscv_udb.idl.symbols import SymbolTable
from riscv_udb.idl.yaml_source import idl_field_source
from riscv_udb.source import SourceText, parse_yaml

from .test_idl_architecture_adapter import _architecture


@pytest.mark.parametrize("header", ["|2", "|2-", "|+2"])
@pytest.mark.parametrize("blank_first", [False, True])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_literal_offsets_keep_blank_lines_chomping_nested_indent_and_crlf(
    header, blank_first, nested, newline
):
    indent = "  " if nested else ""
    lines = ["outer:"] if nested else []
    lines.append(f"{indent}operation(): {header}")
    if blank_first:
        lines.append(f"{indent}    ")
    lines.extend((f"{indent}    missing = 1;", f"{indent}  return;", f"{indent}  "))
    text = newline.join(lines) + newline
    parsed = parse_yaml(text, source="columns.yaml")
    path = ("outer", "operation()") if nested else ("operation()",)
    value = parsed.value["outer"]["operation()"] if nested else parsed.value["operation()"]
    source = idl_field_source(text, parsed.sources[path], value, label="columns.yaml")
    ast = parse_function_body(source.text, source=source)
    table = SymbolTable()
    table.push(ast)
    with pytest.raises(IdlTypeError) as caught:
        ast.type_check(table)
    raw_position = text.index("missing")
    expected_line = text[:raw_position].count("\n") + 1
    expected_column = raw_position - text.rfind("\n", 0, raw_position)
    assert (caught.value.node.lineno, caught.value.node.column) == (
        expected_line,
        expected_column,
    )
    assert source._pos_to_file_offset(caught.value.node.start) == raw_position
    assert source.starting_line == parsed.sources[path].start_line
    assert source.label == "columns.yaml"


@pytest.mark.parametrize("scalar", ['""', "''", ">", "|"])
def test_empty_scalar_keeps_original_header_mark(scalar):
    text = f"operation(): {scalar}\n"
    parsed = parse_yaml(text, source="empty.yaml")
    span = parsed.sources[("operation()",)]
    source = idl_field_source(text, span, "", label="empty.yaml")
    assert source.starting_offset == span.start_column - 1
    assert source.lineno(0) == span.start_line
    assert source.column(0) == span.start_column


def _conditional_architecture(*, csr_base=None, field_base=None, mxlen=None, reset=None):
    original = _architecture()
    globals_source = original.database.idl_sources["isa/globals.isa"]
    original = _architecture(
        sources={
            globals_source.source: SourceText(
                globals_source.source,
                globals_source.text + "\nBits<MXLEN> UNDEFINED_LEGAL;\n"
                "Bits<MXLEN> UNDEFINED_LEGAL_DETERMINISTIC;\n",
            )
        }
    )
    documents = {path: dict(data) for path, data in original.database.documents.items()}
    csr = documents["csr/demo.yaml"]
    if csr_base is not None:
        csr["definedBy"] = {"allOf": [{"extension": {"name": "I"}}, {"xlen": csr_base}]}
    fields = dict(csr["fields"])
    fields["F"] = dict(fields["F"])
    if field_base is not None:
        fields["F"]["definedBy"] = {"xlen": field_base}
    if reset is not None:
        fields["F"]["reset_value()"] = reset
    csr["fields"] = fields
    configuration = Configuration(
        {
            "$schema": "config_schema.json#",
            "kind": "architecture configuration",
            "type": "partially configured",
            "name": "conditional",
            "description": "Explicit structural and machine reset contexts.",
            "mandatory_extensions": [{"name": "I", "version": "1.0.0"}],
            "params": {} if mxlen is None else {"MXLEN": mxlen},
        }
    )
    return Database(documents, idl_sources=original.database.idl_sources).configure(configuration)


@pytest.mark.parametrize("base", [32, 64])
@pytest.mark.parametrize("field_only", [False, True])
def test_structural_csr_and_field_bases_are_symmetric_in_public_compilation(base, field_only):
    compiler = ArchitectureCompiler(
        _conditional_architecture(
            csr_base=None if field_only else base, field_base=base if field_only else None
        )
    )
    opposite = 64 if base == 32 else 32
    if field_only:
        assert compiler.compile_csr("demo", effective_xlen=opposite).effective_xlen == opposite
    else:
        with pytest.raises(DataError, match=f"RV{opposite}"):
            compiler.compile_csr("demo", effective_xlen=opposite)
    for behavior in ("type()", "sw_write(csr_value)"):
        with pytest.raises(DataError, match=f"RV{opposite}"):
            compiler.compile_field("demo", "F", behavior, effective_xlen=opposite)
        assert (
            compiler.compile_field("demo", "F", behavior, effective_xlen=base).effective_xlen
            == base
        )
    result = compiler.type_check()
    assert result.ok
    assert f"CSR demo.F.type()/RV{base}" in result.checked
    assert f"CSR demo.F.type()/RV{opposite}" not in result.checked


@pytest.mark.parametrize("mxlen", [None, 32, 64])
def test_reset_uses_machine_context_preserves_parameter_metadata_and_visits_once(mxlen):
    compiler = ArchitectureCompiler(_conditional_architecture(mxlen=mxlen))
    machine = compiler.global_symbol_table.get("MXLEN")
    for requested in (32, 64):
        if requested not in possible_xlens(compiler.architecture):
            with pytest.raises(DataError, match=f"RV{requested}"):
                compiler.compile_field("demo", "F", "reset_value()", effective_xlen=requested)
            continue
        reset = compiler.compile_field("demo", "F", "reset_value()", effective_xlen=requested)
        assert reset.effective_xlen == mxlen
        assert reset.symtab.get("MXLEN").type is machine.type
        assert reset.symtab.get("MXLEN").value == machine.value
        effective = reset.symtab.get("__effective_xlen")
        assert (effective is None) if mxlen is None else (effective.value == mxlen)
        assert reset.return_value() == 7
    result = compiler.type_check()
    suffix = "MXLEN" if mxlen is None else f"RV{mxlen}"
    assert [name for name in result.checked if ".reset_value()" in name] == [
        f"CSR demo.F.reset_value()/{suffix}"
    ]


def test_actual_dual_width_reset_request_retains_machine_mxlen_context():
    architecture = _conditional_architecture(mxlen=64)
    documents = dict(architecture.database.documents)
    documents["ext/S.yaml"] = {
        "kind": "extension",
        "name": "S",
        "versions": [{"version": "1.0.0", "state": "ratified"}],
    }
    documents["param/SXLEN.yaml"] = {
        "kind": "parameter",
        "name": "SXLEN",
        "definedBy": {"extension": {"name": "S"}},
        "schema": {"type": "array", "items": {"type": "integer", "enum": [32, 64]}},
    }
    configuration = Configuration(
        {
            "$schema": "config_schema.json#",
            "kind": "architecture configuration",
            "type": "partially configured",
            "name": "actual-dual",
            "description": "RV64 machine with both supervisor execution widths.",
            "mandatory_extensions": [
                {"name": "I", "version": "1.0.0"},
                {"name": "S", "version": "1.0.0"},
            ],
            "params": {"MXLEN": 64, "SXLEN": [32, 64]},
        }
    )
    architecture = Database(documents, idl_sources=architecture.database.idl_sources).configure(
        configuration
    )
    assert possible_xlens(architecture) == (32, 64)
    compiler = ArchitectureCompiler(architecture)
    machine = compiler.global_symbol_table.get("MXLEN")
    for requested in (32, 64):
        reset = compiler.compile_field("demo", "F", "reset_value()", effective_xlen=requested)
        assert reset.effective_xlen == 64
        assert reset.symtab.get("MXLEN").type is machine.type
        assert reset.symtab.get("MXLEN").value == 64
        assert reset.symtab.get("__effective_xlen").value == 64
        assert reset.return_value() == 7


@pytest.mark.parametrize(
    "reset",
    [
        "return MXLEN;",
        "if (MXLEN == 32) { return UNDEFINED_LEGAL; } return 3;",
    ],
)
def test_unknown_reset_results_and_conditions_are_not_undefined_sentinels(reset):
    compiler = ArchitectureCompiler(_conditional_architecture(reset=reset))
    field = compiler.global_symbol_table.csr_hash["demo"].fields[0]
    with pytest.raises(IdlValueUnknown):
        _ = field.reset_value


def test_rooted_include_requires_actual_rootless_target_provenance():
    owner = SourceText("isa/globals.isa", '%version: 1.0\ninclude "helpers.idl"\n', "overlay[0]")
    target = SourceText("isa/helpers.idl", "%version: 1.0\n")
    database = Database(
        {},
        idl_sources={owner.source: owner, target.source: target},
        idl_source_roots={"overlay[0]": "/captured/custom"},
    )
    with pytest.raises(DataError, match=r"physical origin.*idl_source_roots.*helpers.idl"):
        database.resolve_idl_include(owner, "helpers.idl")


@pytest.fixture(scope="module")
def genuine_compiler():
    root = Path(__file__).resolve().parents[3]
    database = Database.from_path(root / "spec/std/isa", schemas_path=root / "spec/schemas")
    return ArchitectureCompiler(database.configure(Configuration.load(root / "cfgs/_.yaml")))


@pytest.mark.parametrize("number", range(1, 16, 2))
def test_actual_zcmop_empty_operations_compile(genuine_compiler, number):
    result = genuine_compiler.compile_instruction(f"c.mop.{number}", effective_xlen=32)
    assert result.ast.stmts == ()
    assert result.effective_xlen == 32
    assert result.source.text == ""
    assert result.source.label == f"inst/Zcmop/c.mop.{number}.yaml"


@pytest.mark.parametrize("scalar", ['""', "''", ">", "|"])
def test_empty_idl_scalars_accept_every_yaml_style(scalar):
    text = f"operation(): {scalar}\n"
    parsed = parse_yaml(text, source="empty.yaml")
    source = idl_field_source(
        text, parsed.sources[("operation()",)], parsed.value["operation()"], label="empty.yaml"
    )
    assert source.text == ""
    assert parse_function_body(source.text, source=source).stmts == ()


def _restricted_compiler(*, field_only=False):
    original = _architecture()
    documents = {path: dict(data) for path, data in original.database.documents.items()}
    restriction = {"allOf": [{"extension": {"name": "I"}}, {"xlen": 32}]}
    csr = documents["csr/demo.yaml"]
    if not field_only:
        csr["definedBy"] = restriction
    fields = dict(csr["fields"])
    fields["F"] = {**fields["F"], "definedBy": {"xlen": 32}}
    csr["fields"] = fields
    configuration = Configuration(
        {
            "$schema": "config_schema.json#",
            "kind": "architecture configuration",
            "type": "partially configured",
            "name": "unpinned",
            "description": "Both machine widths are possible.",
            "mandatory_extensions": [{"name": "I", "version": "1.0.0"}],
            "params": {},
        }
    )
    database = Database(documents, idl_sources=original.database.idl_sources)
    return ArchitectureCompiler(database.configure(configuration))


def test_rv32_only_csr_never_compiles_or_is_visited_under_rv64():
    compiler = _restricted_compiler()
    with pytest.raises(DataError, match="RV64"):
        compiler.compile_csr("demo", effective_xlen=64)
    result = compiler.type_check()
    assert not any(
        context.startswith("CSR demo.") and context.endswith("/RV64") for context in result.checked
    )
    assert "CSR demo.sw_read()/RV32" in result.checked


def test_rv32_only_field_rejects_rv64_compilation():
    compiler = _restricted_compiler(field_only=True)
    with pytest.raises(DataError, match="RV64"):
        compiler.compile_field("demo", "F", "type()", effective_xlen=64)


def test_typecheck_filters_csr_and_independent_field_base_restrictions():
    result = _restricted_compiler().type_check()
    assert "CSR demo.sw_read()/RV32" in result.checked
    assert "CSR demo.sw_read()/RV64" not in result.checked
    result = _restricted_compiler(field_only=True).type_check()
    assert "CSR demo.sw_read()/RV64" in result.checked
    assert "CSR demo.F.type()/RV32" in result.checked
    assert "CSR demo.F.type()/RV64" not in result.checked


@pytest.mark.parametrize("sentinel", ["UNDEFINED_LEGAL", "UNDEFINED_LEGAL_DETERMINISTIC"])
def test_real_undefined_reset_declarations_normalize_both_sentinels(sentinel):
    original = _architecture()
    globals_source = original.database.idl_sources["isa/globals.isa"]
    architecture = _architecture(
        sources={
            globals_source.source: SourceText(
                globals_source.source,
                globals_source.text + f"Bits<MXLEN> {sentinel};\n",
            )
        }
    )
    documents = {path: dict(data) for path, data in architecture.database.documents.items()}
    csr = documents["csr/demo.yaml"]
    fields = dict(csr["fields"])
    fields["F"] = {**fields["F"], "reset_value()": f"return {sentinel};"}
    csr["fields"] = fields
    database = Database(documents, idl_sources=architecture.database.idl_sources)
    compiler = ArchitectureCompiler(database.configure(architecture.configuration))
    field = compiler.global_symbol_table.csr_hash["demo"].fields[0]
    assert field.reset_value == "UNDEFINED_LEGAL"


@pytest.mark.parametrize("header", ["|2", "|2-", "|+2"])
def test_explicit_literal_indent_maps_overindented_first_line_exactly(header):
    text = f"operation(): {header}\n    missing = 1;\n  return;\n"
    parsed = parse_yaml(text, source="indent.yaml")
    source = idl_field_source(
        text, parsed.sources[("operation()",)], parsed.value["operation()"], label="indent.yaml"
    )
    ast = parse_function_body(source.text, source=source)
    table = SymbolTable()
    table.push(ast)
    with pytest.raises(IdlTypeError) as caught:
        ast.type_check(table)
    assert (caught.value.node.lineno, caught.value.node.column) == (2, 5)


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("compile_instruction", ("inc",)),
        ("compile_csr", ("demo",)),
        ("compile_field", ("demo", "F", "type()")),
        ("compile_field", ("demo", "F", "sw_write(csr_value)")),
        ("compile_field", ("demo", "F", "reset_value()")),
    ],
)
def test_public_compilation_rejects_impossible_execution_width(method, args):
    compiler = ArchitectureCompiler(_architecture())
    compile_body = getattr(compiler, method)
    assert compile_body(*args, effective_xlen=32).effective_xlen == 32
    with pytest.raises((DataError, ValueError), match=r"XLEN|RV64"):
        compile_body(*args, effective_xlen=64)


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def compiler():
    database = Database.from_path(ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas")
    return ArchitectureCompiler(database.configure(Configuration.load(ROOT / "cfgs/_.yaml")))


@pytest.mark.parametrize("xlen", [32, 64])
def test_actual_rori_body_checks_without_redeclaring_decode_immediate(compiler, xlen):
    compiled = compiler.compile_instruction("rori", effective_xlen=xlen)
    immediate = compiled.symtab.get("shamt")
    assert immediate.decode_var
    assert immediate.type.width == (5 if xlen == 32 else 6)
    assert compiled.effective_xlen == xlen
    assert "inst/B/rori.yaml" in compiled.source.label


def test_genuine_qc_ilut_compiles_with_runtime_double_entry_count():
    configuration = Configuration.load(ROOT / "cfgs/qc_iu.yaml")
    database = Database.from_path(
        ROOT / "spec/std/isa",
        schemas_path=ROOT / "spec/schemas",
        overlays=(ROOT / "spec/custom/isa/qc_iu",),
    )
    compiler = ArchitectureCompiler(database.configure(configuration))
    compiled = compiler.compile_instruction("qc.cm.ilut", effective_xlen=32)
    assert compiled.effective_xlen == 32
    assert compiled.source.label == "overlay[0]:inst/Xqccmi/qc.cm.ilut.yaml"
    count = compiled.symtab.get("double_entry_count")
    assert count is not None
    assert count.type.width == 32
    assert not count.type.is_const
    assert count.value is None
    decode = compiled.symtab.get("ilut_index")
    assert decode.decode_var
    assert decode.type.width == 11
    assert "XReg double_entry_count = {21'b0, CSR[qc.itdec].dec};" in compiled.source.text
    assert "if (ilut_index < double_entry_count)" in compiled.source.text
    assert "(double_entry_count * 8) + ((ilut_index - double_entry_count) * 4)" in (
        compiled.source.text
    )


def _changed_instruction(**changes):
    original = _architecture()
    documents = {path: dict(data) for path, data in original.database.documents.items()}
    instruction = documents["inst/inc.yaml"]
    instruction.pop("operation()")
    instruction.update(changes)
    database = Database(documents, idl_sources=original.database.idl_sources)
    return ArchitectureCompiler(database.configure(original.configuration))


def test_known_absent_instruction_has_no_attempt_or_coverage_gap():
    result = _changed_instruction(definedBy=False).type_check()
    assert result.complete
    assert result.unavailable == ()
    assert not any(context.startswith("instruction inc/") for context in result.checked)


def test_present_non_string_body_is_diagnostic_not_unavailable():
    result = _changed_instruction(**{"operation()": None}).type_check()
    assert not result.complete
    assert result.unavailable == ()
    assert "instruction inc/RV32" in result.checked
    assert [(item.context, type(item.error)) for item in result.diagnostics] == [
        ("instruction inc/RV32", DataError)
    ]


def test_unavailable_source_is_honest_immutable_record_behavior_reference():
    result = _changed_instruction().type_check()
    assert result.ok
    assert not result.complete
    result.raise_errors()
    unavailable = result.unavailable[0]
    assert unavailable.source == "inst/inc.yaml#/operation()"
    assert unavailable.behavior == "operation()"
    with pytest.raises(FrozenInstanceError):
        unavailable.reason = "fabricated semantics"


def _compiler(*, operation="g = imm;"):
    original = _architecture(operation=operation)
    documents = {path: dict(data) for path, data in original.database.documents.items()}
    missing = dict(documents["inst/inc.yaml"])
    missing["name"] = "missing"
    missing.pop("operation()")
    documents["inst/missing.yaml"] = missing
    database = Database(documents, idl_sources=original.database.idl_sources)
    return ArchitectureCompiler(database.configure(original.configuration))


def test_absent_operation_is_explicit_unavailable_not_successful_compilation():
    compiler = _compiler()
    with pytest.raises(DataError, match=r"operation"):
        compiler.compile_instruction("missing", effective_xlen=32)
    result = compiler.type_check()
    assert result.ok
    assert not result.complete
    assert not result.diagnostics
    assert "instruction inc/RV32" in result.checked
    assert "instruction missing/RV32" not in result.checked
    assert len(result.unavailable) == 1
    unavailable = result.unavailable[0]
    assert unavailable.context == "instruction missing/RV32"
    assert "inst/missing.yaml" in str(unavailable.source)
    assert "operation()" in unavailable.reason


def test_invalid_present_body_stays_diagnostic_beside_unavailable_source():
    result = _compiler(operation="g = unknown;").type_check()
    assert not result.ok
    assert not result.complete
    assert len(result.unavailable) == 1
    assert [(item.context, type(item.error)) for item in result.diagnostics] == [
        ("instruction inc/RV32", IdlTypeError)
    ]


def test_empty_present_operation_is_checked_not_unavailable():
    result = ArchitectureCompiler(_architecture(operation="")).type_check()
    assert result.ok
    assert result.complete
    assert not result.unavailable
    assert "instruction inc/RV32" in result.checked


def test_existing_result_constructor_keeps_complete_default():
    result = ArchitectureTypeCheckResult(("existing",), ())
    assert result.ok
    assert result.complete
    assert result.unavailable == ()
