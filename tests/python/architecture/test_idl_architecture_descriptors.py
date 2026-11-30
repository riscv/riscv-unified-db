# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Tests for CSR descriptors and functions in the architecture symbol table."""

import pytest

from udb import Configuration, Database
from udb.architecture.compiler.compile import ArchitectureCompiler
from udb.architecture.compiler.environment import (
    idl_environment,
    symbol_table,
)
from udb.idl.errors import IdlTypeError, IdlValueUnknown
from udb.idl.parser import parse_expression
from udb.idl.symbols import SymbolTable
from udb.idl.types import CsrFieldLike, CsrLike, FunctionType
from udb.source import SourceText

from .test_idl_architecture_adapter import _architecture


def _field_architecture(*, condition=True, access="RO", reset=7):
    architecture = _architecture()
    documents = {path: dict(data) for path, data in architecture.database.documents.items()}
    csr = documents["csr/demo.yaml"]
    fields = dict(csr["fields"])
    fields["F"] = {
        "definedBy": condition,
        "location_rv32": "3-0",
        "location_rv64": "7-0",
        "type": access,
        "reset_value": reset,
    }
    csr["fields"] = fields
    return Database(documents, idl_sources=architecture.database.idl_sources).configure(
        architecture.configuration
    )


def test_public_symbol_table_has_descriptor_protocol_and_ro_value():
    architecture = _field_architecture()
    table = symbol_table(architecture)
    csr = table.csr_hash["demo"]
    field = csr.fields[0]
    assert isinstance(csr, CsrLike)
    assert isinstance(field, CsrFieldLike)
    assert csr.address == 0x100
    assert field.defined_in_all_bases is True
    assert field.defined_in_base32 is True
    assert field.defined_in_base64 is True
    assert field.exists is True
    assert field.reset_value == 7
    assert field.type(32) == "RO"
    expression = parse_expression("CSR[demo].F")
    expression.type_check(table)
    assert expression.value(table) == 7
    direct = SymbolTable(idl_environment(architecture))
    assert direct.csr_hash["demo"].fields[0].type(32) == "RO"
    assert direct.csr_hash["demo"].fields[0].reset_value == 7
    assert parse_expression("CSR[demo].F").value(direct) == 7


@pytest.mark.parametrize(
    ("value", "access", "reset"),
    [("rw", "RW", 0), ("read-only-0", "RO", 0), ("read-only-1", "RO", 1)],
)
def test_field_type_and_reset_follow_configured_parameter(value, access, reset):
    architecture = _architecture()
    documents = {path: dict(data) for path, data in architecture.database.documents.items()}
    documents["param/F_TYPE.yaml"] = {
        "kind": "parameter",
        "name": "F_TYPE",
        "definedBy": True,
        "schema": {"type": "string", "enum": ["rw", "read-only-0", "read-only-1"]},
    }
    csr = documents["csr/demo.yaml"]
    csr["fields"] = {
        "F": {
            "location": "3-0",
            "type()": 'return (F_TYPE == "rw") ? CsrFieldType::RW : CsrFieldType::RO;',
            "reset_value()": 'return (F_TYPE == "read-only-1") ? 1 : 0;',
        }
    }
    data = architecture.configuration.to_dict()
    data["params"]["F_TYPE"] = value
    configured = Database(documents, idl_sources=architecture.database.idl_sources).configure(
        Configuration(data)
    )
    field = symbol_table(configured).csr_hash["demo"].fields[0]
    assert field.type(32) == access
    assert field.reset_value == reset


def test_field_properties_do_not_treat_bound_predicates_as_true():
    table = symbol_table(_field_architecture(condition={"xlen": 32}))
    field = table.csr_hash["demo"].fields[0]
    assert field.defined_in_all_bases is False
    assert field.base32_only is True
    assert field.base64_only is False
    assert parse_expression("CSR[demo].F").type(table).width == 4


def test_absent_field_read_is_zero_not_a_truthy_bound_method():
    table = symbol_table(_field_architecture(condition={"xlen": 64}))
    assert table.csr_hash["demo"].fields[0].exists is False
    assert parse_expression("CSR[demo].F").value(table) == 0


def test_non_ro_and_undefined_reset_stay_explicitly_unknown():
    for architecture in (
        _field_architecture(access="RW"),
        _field_architecture(reset="UNDEFINED_LEGAL"),
    ):
        with pytest.raises(IdlValueUnknown):
            parse_expression("CSR[demo].F").value(symbol_table(architecture))


def test_explicit_sw_write_uses_source_defined_bitfield_even_for_absent_fields():
    architecture = _field_architecture(condition=False)
    documents = {path: dict(data) for path, data in architecture.database.documents.items()}
    csr = documents["csr/demo.yaml"]
    field = dict(csr["fields"]["F"])
    field["sw_write(csr_value)"] = "return csr_value.F;"
    csr["fields"] = {"F": field}
    architecture = Database(documents, idl_sources=architecture.database.idl_sources).configure(
        architecture.configuration
    )
    compiler = ArchitectureCompiler(architecture)
    assert compiler.global_symbol_table.csr_hash["demo"].fields[0].exists is False
    result = compiler.compile_field("demo", "F", "sw_write(csr_value)", effective_xlen=32)
    result.symtab.get("csr_value").value = 9
    assert result.return_value() == 9
    assert not any(".F.sw_write" in name for name in compiler.type_check().checked)


@pytest.mark.parametrize("argument", ["mode", "tinst_value"])
def test_public_function_argument_can_shadow_registered_global_function(argument):
    architecture = _architecture()
    source = architecture.database.idl_sources["isa/globals.isa"]
    architecture = _architecture(
        sources={
            source.source: SourceText(
                source.source,
                source.text + f"\nfunction {argument} {{ returns Bits<8> "
                "description { Global function. } body { return 1; } }\n"
                f"function local_arg {{ returns Bits<8> arguments Bits<8> {argument} "
                f"description {{ Local argument. }} body {{ return {argument}; }} }}\n",
            )
        }
    )
    compiler = ArchitectureCompiler(architecture)
    result = compiler.compile_function("local_arg")
    result.symtab.get(argument).value = 5
    assert result.return_value() == 5
    assert isinstance(compiler.global_symbol_table.get(argument), FunctionType)


def test_public_function_still_rejects_duplicate_arguments_in_its_own_scope():
    architecture = _architecture()
    source = architecture.database.idl_sources["isa/globals.isa"]
    architecture = _architecture(
        sources={
            source.source: SourceText(
                source.source,
                source.text + "\nfunction duplicate { returns Bits<8> "
                "arguments Bits<8> mode, Bits<8> mode "
                "description { Duplicate arguments. } body { return mode; } }\n",
            )
        }
    )
    with pytest.raises(IdlTypeError, match="already bound in this scope"):
        ArchitectureCompiler(architecture).compile_function("duplicate")
