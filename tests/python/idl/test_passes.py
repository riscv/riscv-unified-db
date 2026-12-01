# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Semantic tests for the IDL analysis passes."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from udb.idl import parse
from udb.idl.errors import IdlTypeError, IdlValueUnknown
from udb.idl.parser import parse_expression, parse_function_body
from udb.idl.passes import (
    RegisterRef,
    destination_registers,
    prune,
    reachable_functions,
    referenced_csrs,
    source_registers,
)
from udb.idl.symbols import IdlEnvironment, SymbolTable, Var
from udb.idl.types import Type, TypeKind

BITS8 = Type(TypeKind.BITS, width=8)


def scoped_table(**variables):
    table = SymbolTable()
    for name, (dtype, value) in variables.items():
        table.add(name, Var(name, dtype, value))
    table.push(None)
    return table


def functions(text):
    tree = parse("%version: 1.0\n" + text, "isa")
    table = SymbolTable()
    tree.add_global_symbols(table)
    return tree, table


def test_pruned_loop_preserves_changing_array_index_semantics():
    text = "Bits<8> j=0; Bits<8> x=0;for(Bits<8> i=0;i<3;i++){a[j]=9; j=j+1; x=a[1];} return x;"
    dtype = Type(TypeKind.ARRAY, width=3, sub_type=BITS8)
    original = parse(text, "function_body")
    result = prune(original, scoped_table(a=(dtype, [1, 2, 3])))
    assert original.return_value(scoped_table(a=(dtype, [1, 2, 3]))) == 9
    assert result.return_value(scoped_table(a=(dtype, [1, 2, 3]))) == 9


def test_linear_unknown_index_write_does_not_fold_old_array_element():
    original = parse("Bits<8> a[2]=[1,2]; a[u]=5; return a[0];", "function_body")
    result = prune(original, scoped_table(u=(BITS8, None)))
    assert result.children[-1].to_idl() == "return a[0];"


@pytest.mark.parametrize(
    "body",
    [
        "Bits<8> x=0; for(Bits<8> i=0;i<2;i++){if(x==1){c();} x=1;}",
        "Bits<8> a[2]=[0,0]; a[u]=1; if(a[0]==1){c();}",
    ],
)
def test_reachability_includes_calls_after_possible_loop_or_array_writes(body):
    _, table = functions(
        "function c {description {c} body {}}"
        "function g {arguments Bits<8> u description {g} body {" + body + "}}"
    )
    definition = table.get("g").func_def_ast
    before = definition.to_h()
    assert {callee.name for callee in reachable_functions(definition.body, table)} == {"c"}
    assert definition.to_h() == before


def test_known_branch_pruning_preserves_lexical_scope_on_reparse():
    text = "if(true){Bits<8> t=1; x=t;} Bits<8> t=u; return t;"
    table = scoped_table(u=(BITS8, None), x=(BITS8, None))
    result = prune(parse(text, "function_body"), table)
    reparsed = parse(result.to_idl(), "function_body")
    runtime = scoped_table(u=(BITS8, 7), x=(BITS8, None))
    runtime.add("__expected_return_type", BITS8)
    reparsed.type_check(runtime)
    assert reparsed.return_value(runtime) == 7


@pytest.mark.parametrize("discover", [source_registers, destination_registers])
@pytest.mark.parametrize(
    "text",
    [
        "Bits<5> r=rs1; X[r]=X[r];",
        "for(Bits<5> i=0;i<4;i++){X[i]=X[i+1];}",
    ],
)
def test_local_register_indices_are_complex_not_missing_symbols(discover, text):
    table = _register_symtab()
    table.get("rs1").value = None
    with pytest.raises(IdlValueUnknown):
        discover(parse(text, "function_body"), table)
    assert table.get("r") is None
    assert table.get("i") is None
    assert table.get("rs1").value is None


@pytest.mark.parametrize("identity", ["x & 8'h0F", "x | 8'h00"])
def test_bitwise_identity_pruning_preserves_width_and_runtime_value(identity):
    table = scoped_table(x=(Type(TypeKind.BITS, width=4), None))
    original = parse(f"({identity}) << 4", "expression")
    result = prune(original, table)
    assert original.type(table).width == 8
    assert result.type(table).width == 8
    runtime = scoped_table(x=(Type(TypeKind.BITS, width=4), 5))
    assert original.value(runtime) == 80
    assert result.value(runtime) == 80


def test_reachability_accepts_function_definition_root_with_argument_bindings():
    _, table = functions(
        "function c {description {c} body {}}"
        "function g {arguments Bits<8> u description {g} body {if(u==1){c();}}}"
    )
    definition = table.get("g").func_def_ast
    assert {callee.name for callee in reachable_functions(definition, table)} == {"c"}
    assert table.get("u") is None


def _runtime(**values):
    table = SymbolTable()
    for name, (dtype, value) in values.items():
        table.add(name, Var(name, dtype, value))
    table.push()
    table.add("__expected_return_type", BITS8)
    return table.deep_clone()


def test_loop_stable_index_keeps_unwritten_element_precision_and_caller_array():
    dtype = Type(TypeKind.ARRAY, width=3, sub_type=BITS8)
    table = _runtime(a=(dtype, [1, 2, 3]))
    node = parse(
        "Bits<8> j=0; Bits<8> x=0; for(Bits<8> i=0;i<3;i++){a[j]=9; x=a[1];} return x;",
        "function_body",
    )
    result = prune(node, table)
    assert "x = 8'2;" in result.to_idl()
    assert node.return_value(_runtime(a=(dtype, [1, 2, 3]))) == 2
    assert result.return_value(_runtime(a=(dtype, [1, 2, 3]))) == 2
    assert table.get("a").value == [1, 2, 3]


def test_loop_changing_index_before_write_preserves_runtime_value():
    dtype = Type(TypeKind.ARRAY, width=4, sub_type=BITS8)
    node = parse(
        "Bits<8> j=0; Bits<8> x=0; for(Bits<8> i=0;i<3;i++){j=j+1; a[j]=9; x=a[1];} return x;",
        "function_body",
    )
    result = prune(node, _runtime(a=(dtype, [1, 2, 3, 4])))
    assert node.return_value(_runtime(a=(dtype, [1, 2, 3, 4]))) == 9
    assert result.return_value(_runtime(a=(dtype, [1, 2, 3, 4]))) == 9


@pytest.mark.parametrize("condition", ["true", "false"])
def test_selected_declaring_branches_keep_scope_and_dead_statement_elimination(condition):
    node = parse(
        f"if({condition}){{Bits<8> t=1; return t;}}else{{Bits<8> t=2; return t;}} return 99;",
        "function_body",
    )
    result = prune(node, _runtime())
    assert "99" not in result.to_idl()
    reparsed = parse(result.to_idl(), "function_body")
    reparsed.type_check(_runtime())
    assert reparsed.return_value(_runtime()) == (1 if condition == "true" else 2)


@pytest.mark.parametrize("discover", [source_registers, destination_registers])
def test_local_register_values_follow_assignments_without_caller_or_ast_mutation(discover):
    table = _register_symtab()
    node = parse("Bits<5> r=rs1; X[r]=X[r]; r=5; X[r]=X[r];", "function_body")
    original = node.to_h()
    assert discover(node, table) == frozenset({RegisterRef("X", 3), RegisterRef("X", 5)})
    assert table.get("r") is None
    assert table.get("rs1").value == 3
    assert node.to_h() == original


@pytest.mark.parametrize("discover", [source_registers, destination_registers])
def test_loop_local_index_and_shadowing_remain_precise(discover):
    table = _register_symtab()
    node = parse(
        "Bits<5> r=7; for(Bits<5> i=0;i<4;i++){Bits<5> r=3; X[r]=X[r];} X[r]=X[r];",
        "function_body",
    )
    assert discover(node, table) == frozenset({RegisterRef("X", 3), RegisterRef("X", 7)})
    assert table.get("r") is None


def test_bitwise_same_width_identities_still_specialize():
    table = _runtime(x=(BITS8, None))
    for text in ("x & 8'hff", "x | 8'h00"):
        result = prune(parse(text, "expression"), table)
        assert result.to_idl() == "x"
        assert result.type(table).width == 8


ARRAY = Type(TypeKind.ARRAY, width=3, sub_type=BITS8)
INDEX_ARRAY = Type(TypeKind.ARRAY, width=1, sub_type=BITS8)


@pytest.mark.parametrize("index", ["b[0]", "k"])
def test_carried_array_index_and_local_alias_keep_runtime_semantics(index):
    text = (
        "Bits<8> x=0; for(Bits<8> i=0;i<3;i++){"
        f"Bits<8> k=b[0]; a[{index}]=9; b[0]=b[0]+1; x=a[1];"
        "} return x;"
    )
    original = parse(text, "function_body")
    caller = _runtime(a=(ARRAY, [1, 2, 3]), b=(INDEX_ARRAY, [0]))
    before = original.to_h()
    result = prune(original, caller)
    values = {"a": (ARRAY, [1, 2, 3]), "b": (INDEX_ARRAY, [0])}
    assert original.return_value(_runtime(**values)) == 9
    assert result.return_value(_runtime(**values)) == 9
    assert original.to_h() == before
    assert caller.get("a").value == [1, 2, 3]
    assert caller.get("b").value == [0]


def test_constant_local_index_preserves_unwritten_array_element_precision():
    original = parse(
        "Bits<8> x=0; for(Bits<8> i=0;i<3;i++){Bits<8> k=0; a[k]=9; x=a[1];}return x;",
        "function_body",
    )
    result = prune(original, _runtime(a=(ARRAY, [1, 2, 3])))
    assert "x = 8'2;" in result.to_idl()
    assert result.return_value(_runtime(a=(ARRAY, [1, 2, 3]))) == 2


def test_shadowed_index_and_array_writes_do_not_invalidate_outer_bindings():
    original = parse(
        "for(Bits<8> i=0;i<3;i++){Bits<8> k=i; Bits<8> a[3]=[0,0,0]; a[k]=9;}return a[k];",
        "function_body",
    )
    caller = _runtime(a=(ARRAY, [1, 2, 3]), k=(BITS8, 1))
    result = prune(original, caller)
    assert result.children[-1].to_idl() == "return 8'2;"
    assert caller.get("a").value == [1, 2, 3]
    assert caller.get("k").value == 1


@pytest.mark.parametrize("analyze", [prune, reachable_functions])
@pytest.mark.parametrize(
    "body",
    [
        "for(Bits<8> i=0;i<3;i++){a[typo]=9;}",
        "for(Bits<8> i=0;i<3;i++){missing[i]=9;}",
        "for(Bits<8> i=0;i<3;i++){Bits<8> k=typo; a[k]=9;}",
    ],
)
def test_missing_symbols_are_not_converted_to_unknown(analyze, body):
    with pytest.raises(IdlTypeError, match=r"typo|missing"):
        analyze(parse(body, "function_body"), _runtime(a=(ARRAY, [1, 2, 3])))


def test_runtime_context_helper_owns_supplied_mutable_arrays():
    values = {"a": (ARRAY, [1, 2, 3]), "b": (INDEX_ARRAY, [0])}
    first = _runtime(**values)
    second = _runtime(**values)
    assert first.get("a").value is not values["a"][1]
    assert first.get("b").value is not values["b"][1]
    assert first.get("a").value is not second.get("a").value
    first.get("a").value[0] = 9
    first.get("b").value[0] = 3
    assert second.get("a").value == values["a"][1] == [1, 2, 3]
    assert second.get("b").value == values["b"][1] == [0]


@pytest.mark.parametrize("index", ["b[0]", "k"])
def test_carried_array_pruning_preserves_execution_in_independent_contexts(index):
    original = parse(
        "Bits<8> x=0; for(Bits<8> i=0;i<3;i++){"
        f"Bits<8> k=b[0]; a[{index}]=9; b[0]=b[0]+1; x=a[1];"
        "} return x;",
        "function_body",
    )
    caller = _runtime(a=(ARRAY, [1, 2, 3]), b=(INDEX_ARRAY, [0]))
    before = original.to_h()
    result = prune(original, caller)
    original_context = caller.deep_clone()
    pruned_context = caller.deep_clone()
    assert original_context.get("a").value is not pruned_context.get("a").value
    assert original_context.get("b").value is not pruned_context.get("b").value
    assert original.return_value(original_context) == 9
    assert result.return_value(pruned_context) == 9
    assert parse(result.to_idl(), "function_body").return_value(caller.deep_clone()) == 9
    assert original_context.get("a").value == pruned_context.get("a").value == [9, 9, 9]
    assert original_context.get("b").value == pruned_context.get("b").value == [3]
    assert original.to_h() == before
    assert caller.get("a").value == [1, 2, 3]
    assert caller.get("b").value == [0]


LOOPS = [
    "for(Bits<8> i=0;i<3;i++){Bits<8> k=i; a[k]=9;}",
    "for(Bits<8> i=0;i<2;i++){for(Bits<8> k=0;k<3;k++){a[k]=9;}}",
]


@pytest.mark.parametrize("loop", LOOPS)
def test_local_and_nested_loop_indices_preserve_pruned_execution(loop):
    original = parse(loop + "return a[0];", "function_body")
    caller = scoped_table(a=(ARRAY, [1, 2, 3]))
    result = prune(original, caller)
    assert caller.get("a").value == [1, 2, 3]
    assert original.return_value(scoped_table(a=(ARRAY, [1, 2, 3]))) == 9
    assert result.return_value(scoped_table(a=(ARRAY, [1, 2, 3]))) == 9


@pytest.mark.parametrize("loop", LOOPS)
def test_local_and_nested_loop_indices_do_not_break_reachability(loop):
    _, table = functions(
        "function c {description {c} body {}}"
        "function g {description {g} body {" + loop + "if(a[0]==9){c();}}}"
    )
    table.add("a", Var("a", ARRAY, [1, 2, 3]))
    assert {callee.name for callee in reachable_functions(table.get("g").func_def_ast, table)} == {
        "c"
    }
    assert table.get("a").value == [1, 2, 3]


@pytest.mark.parametrize("action", ["a[b[0]]=9;", "Bits<8> x=a[b[0]];"])
def test_unknown_element_used_as_index_remains_symbolic_in_pruning(action):
    array = Type(TypeKind.ARRAY, width=1, sub_type=BITS8)
    caller = scoped_table(a=(ARRAY, [1, 2, 3]), b=(array, [0]), u=(BITS8, None))
    original = parse("if(u==1){b[0]=1;}" + action + "return a[0];", "function_body")
    result = prune(original, caller)
    for flag in (0, 1):
        values = {"a": (ARRAY, [1, 2, 3]), "b": (array, [0]), "u": (BITS8, flag)}
        assert result.return_value(scoped_table(**values)) == original.return_value(
            scoped_table(**values)
        )
    assert caller.get("a").value == [1, 2, 3]
    assert caller.get("b").value == [0]


@dataclass
class _RegisterFile:
    name: str
    register_length: str
    registers: tuple[object, ...]


def _register_symtab() -> SymbolTable:
    env = IdlEnvironment(
        mxlen=64,
        register_files=(
            _RegisterFile("X", "return MXLEN;", tuple(range(32))),
            _RegisterFile("F", "return 64;", tuple(range(32))),
        ),
    )
    symtab = SymbolTable(env)
    bits5 = Type(TypeKind.BITS, width=5)
    bits64 = Type(TypeKind.BITS, width=64)
    symtab.add("rs1", Var("rs1", bits5, 3))
    symtab.add("rd", Var("rd", bits5, 7))
    symtab.add("unknown_idx", Var("unknown_idx", bits5))
    symtab.add(
        "CONST_IDX",
        Var("CONST_IDX", bits5.make_const()),
    )
    symtab.add("v", Var("v", bits64))
    return symtab


def test_referenced_csrs_walks_reads_fields_and_software_writes() -> None:
    body = parse_function_body("Bits<32> a = $bits(CSR[testcsr]); CSR[mockcsr].sw_write(a);")
    assert referenced_csrs(body) == frozenset({"mockcsr", "testcsr"})


def test_register_discovery_known_and_nested_destinations() -> None:
    symtab = _register_symtab()
    assert source_registers(parse_expression("F[rs1]"), symtab) == frozenset({RegisterRef("F", 3)})
    assert destination_registers(parse_function_body("F[rd][3] = 1;"), symtab) == frozenset(
        {RegisterRef("F", 7)}
    )
    assert destination_registers(parse_function_body("F[rd][7:0] = 8'hff;"), symtab) == frozenset(
        {RegisterRef("F", 7)}
    )


def test_register_discovery_uses_standalone_idl_for_symbolic_const_index() -> None:
    symtab = _register_symtab()
    assert source_registers(parse_expression("F[CONST_IDX]"), symtab) == frozenset(
        {RegisterRef("F", "CONST_IDX")}
    )


def test_register_discovery_rejects_runtime_only_index() -> None:
    symtab = _register_symtab()
    with pytest.raises(IdlValueUnknown):
        source_registers(parse_expression("F[unknown_idx]"), symtab)
    with pytest.raises(IdlValueUnknown):
        destination_registers(
            parse_function_body("F[unknown_idx] = v;"),
            symtab,
        )


def test_local_array_is_not_a_register_file() -> None:
    symtab = _register_symtab()
    local_array = Type(
        TypeKind.ARRAY,
        sub_type=Type(TypeKind.BITS, width=64),
        width=4,
    )
    symtab.add("values", Var("values", local_array))
    assert source_registers(parse_expression("values[1]"), symtab) == frozenset()
