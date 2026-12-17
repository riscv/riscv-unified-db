# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Focused statement integration and safe unknown-write regressions."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from riscv_udb.idl import parse_constraint_body
from riscv_udb.idl.ast import ConditionalStatement, Node, UnknownLiteral
from riscv_udb.idl.errors import IdlInternalError, IdlTypeError, IdlValueUnknown
from riscv_udb.idl.parser import parse_expression, parse_function_body, parse_isa
from riscv_udb.idl.symbols import EnumDef, IdlEnvironment, SymbolTable, Var
from riscv_udb.idl.types import (
    BOOL_TYPE,
    VOID_TYPE,
    BitfieldType,
    Qualifier,
    StructType,
    Type,
    TypeKind,
)

from .semantics_helpers import make_symtab, run_semantic_case

ISA_PROGRAM = (
    "%version: 1.0\n"
    "enum E { ONE }\n"
    "bitfield (8) B { LO 3-0 }\n"
    "struct S { Bits<8> field; }\n"
    "Bits<8> Constant = seven();\n"
    "function seven { returns Bits<8> description { seven } body { return 7; } }\n"
    "function echo { returns S arguments S value description { echo } body { return value; } }\n"
)


def test_isa_registers_types_signatures_and_globals_once(monkeypatch):
    table = SymbolTable()
    node = parse_isa(ISA_PROGRAM)
    registrations = []
    add = SymbolTable.add
    add_unique = SymbolTable.add_unique

    def record_add(self, name, value):
        if self is table:
            registrations.append(name)
        add(self, name, value)

    def record_add_unique(self, name, value):
        if self is table:
            registrations.append(name)
        add_unique(self, name, value)

    monkeypatch.setattr(SymbolTable, "add", record_add)
    monkeypatch.setattr(SymbolTable, "add_unique", record_add_unique)
    node.add_global_symbols(table)
    node.type_check(table)
    assert registrations == ["E", "B", "S", "seven", "echo", "Constant"]
    assert table.get("Constant").value == 7
    assert parse_expression("seven()").value(table) == 7


def test_isa_valid_program_signatures_and_global_initializer():
    result = run_semantic_case(
        {
            "id": "valid_isa_registration",
            "root": "isa",
            "text": ISA_PROGRAM,
            "observe": {"symbols": ["Constant"], "functions": True},
        }
    )
    assert result["ok"] is True
    assert result["symbols"]["Constant"]["value"] == {"known": True, "value": "7"}
    assert [function["name"] for function in result["functions"]] == ["seven", "echo"]
    assert result["functions"][1]["arguments"][0][0]["text"] == "struct S"
    assert result["functions"][1]["return_type"]["text"] == "struct S"


@pytest.mark.parametrize("clone", ["original", "global", "deep", "deep_without_values"])
def test_environment_builtin_enums_validate_generated_declarations(clone):
    original = SymbolTable(IdlEnvironment(builtin_enums=(EnumDef("InterruptCode", (1,), ("X",)),)))
    if clone == "global":
        table = original.global_clone()
    elif clone.startswith("deep"):
        table = original.deep_clone(clone_values=clone == "deep")
    else:
        table = original
    enum_type = table.get("InterruptCode")
    assert enum_type.is_builtin is True
    assert enum_type.element_names == ("X",)
    assert enum_type.element_values == (1,)
    node = parse_isa("%version: 1.0\ngenerated enum InterruptCode;\n")
    node.add_global_symbols(table)
    node.type_check(table)
    assert table.get("InterruptCode") is enum_type


def test_generated_enum_rejects_ordinary_user_enum():
    table = SymbolTable()
    parse_isa("%version: 1.0\nenum InterruptCode { X }\n").type_check(table)
    assert table.get("InterruptCode").is_builtin is False
    with pytest.raises(IdlTypeError, match="InterruptCode is not a builtin enum"):
        parse_isa("%version: 1.0\ngenerated enum InterruptCode;\n").type_check(table)


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize(
    "text",
    [
        "-> P == true;",
        "-> 4 == true;",
        "(P == true) -> true;",
        "false -> 4 == true;",
    ],
)
def test_implication_recursively_rejects_incompatible_comparisons(text, strict):
    table = SymbolTable()
    table.add("P", Var("P", Type(TypeKind.BITS, width=8), 4))
    with pytest.raises(IdlTypeError):
        parse_constraint_body(text).type_check(table, strict=strict)


def test_implication_recursively_validates_function_argument_enum_members():
    table = SymbolTable(IdlEnvironment(builtin_enums=(EnumDef("ExtensionName", (0,), ("I",)),)))
    parse_isa(
        "%version: 1.0\n"
        "generated enum ExtensionName;\n"
        "function has_extension { returns Boolean arguments ExtensionName ext "
        "description { predicate } body { return true; } }\n"
    ).type_check(table)
    valid = parse_constraint_body("-> has_extension(ExtensionName::I);")
    valid.type_check(table)
    assert valid.satisfied(table) is True
    with pytest.raises(IdlTypeError, match="MISSING"):
        parse_constraint_body("-> has_extension(ExtensionName::MISSING);").type_check(table)


def test_implication_forwards_strict_to_both_operands(monkeypatch):
    node = parse_constraint_body("true -> false;")
    implication = node.children[0].children[0]
    table = SymbolTable()
    checked = []

    def check_operand(self, symtab, *, strict=False):
        checked.append((self, symtab, strict))

    monkeypatch.setattr(type(implication.antecedent), "type_check", check_operand)
    monkeypatch.setattr(type(implication.consequent), "type_check", check_operand)
    node.type_check(table, strict=True)
    assert checked == [
        (implication.antecedent, table, True),
        (implication.consequent, table, True),
    ]


@pytest.mark.parametrize("text", ["-> P == 4;", "(P == 4) -> P != 0;"])
def test_implication_recursive_check_preserves_valid_comparisons(text):
    table = SymbolTable()
    table.add("P", Var("P", Type(TypeKind.BITS, width=8), 4))
    node = parse_constraint_body(text)
    node.type_check(table, strict=True)
    assert node.satisfied(table) is True


@pytest.mark.parametrize("text", ["Bits<8> x; Bits<8> x;", "Bits<8> x, x;"])
def test_duplicate_declaration_policy_is_same_scope_only(text):
    table = SymbolTable()
    table.push(None)
    with pytest.raises(IdlTypeError, match=r"(already declared|Duplicate variable)"):
        parse_function_body(text).type_check(table)


def test_assignment_memoization_does_not_leak_between_equal_named_tables():
    node = parse_function_body("x = 7;")
    first = SymbolTable()
    second = SymbolTable()
    for table in (first, second):
        table.push(None)
        table.add("x", Var("x", Type(TypeKind.BITS, width=8), 0))
        node.type_check(table)
    node.children[0].execute(first)
    assert first.get("x").value == 7
    assert second.get("x").value == 0
    node.children[0].execute(second)
    assert second.get("x").value == 7


@pytest.mark.parametrize(
    ("statement", "target_type", "initial"),
    [
        (
            "x[1] = 3 if (a);",
            Type(TypeKind.ARRAY, width=2, sub_type=Type(TypeKind.BITS, width=8)),
            [1, 2],
        ),
        (
            "x[1][3:0] = 3 if (a);",
            Type(TypeKind.ARRAY, width=2, sub_type=Type(TypeKind.BITS, width=8)),
            [1, 2],
        ),
        ("x[3:0] = 3 if (a);", Type(TypeKind.BITS, width=8), 1),
        (
            "x.field = 3 if (a);",
            StructType("S", [Type(TypeKind.BITS, width=8)], ["field"]),
            {"field": 1},
        ),
        ("x++ if (a);", Type(TypeKind.BITS, width=8), 1),
        ("x-- if (a);", Type(TypeKind.BITS, width=8), 1),
    ],
)
def test_unknown_conditional_aggregate_and_increment_writes(statement, target_type, initial):
    table = SymbolTable()
    table.push(None)
    table.add("a", Var("a", BOOL_TYPE))
    table.add("x", Var("x", target_type, initial))
    if statement.startswith(("x++", "x--")):
        action = parse_expression(statement[:3])
        conditional = ConditionalStatement(
            source=action.source,
            start=action.start,
            end=action.end,
            children=(action, parse_expression("a")),
        )
    else:
        conditional = parse_function_body(statement).children[0]
    conditional.type_check(table)
    with pytest.raises(IdlValueUnknown):
        conditional.execute(table)
    assert table.get("x").value is None


def test_unknown_conditional_destructuring_invalidates_every_destination():
    table = make_symtab()
    parse_isa(
        "%version: 1.0\n"
        "function pair { returns Bits<8>, Bits<8> description { pair } body { return 1, 2; } }"
    ).type_check(table)
    table.push(None)
    table.add("a", Var("a", BOOL_TYPE))
    table.add("x", Var("x", Type(TypeKind.BITS, width=8), 1))
    table.add("y", Var("y", Type(TypeKind.BITS, width=8), 2))
    node = parse_function_body("(x, y) = pair() if (a);")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get("x").value is None
    assert table.get("y").value is None


def test_unknown_conditional_register_write_does_not_mutate_runtime_binding():
    table = make_symtab({"mxlen": 64, "register_files": [{"name": "F", "width": 32, "count": 4}]})
    registers = table.get("F").value
    table.push(None)
    table.add("a", Var("a", BOOL_TYPE))
    node = parse_function_body("F[1] = 3 if (a);")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get("F").value is registers


def test_unsupported_invalidation_is_not_a_silent_success():
    node = parse_expression("1")
    with pytest.raises(IdlInternalError, match="nullify_assignments"):
        node.nullify_assignments(SymbolTable())


def test_void_return_and_fetch_body_in_explicit_scope():
    table = SymbolTable()
    fetch = parse_isa("%version: 1.0\nfetch { return 0; }").fetch
    table.push(fetch)
    table.add("INSTR_ENC_WIDTH", Var("INSTR_ENC_WIDTH", Type(TypeKind.BITS, width=8), 16))
    table.add("__expected_return_type", fetch.return_type(table))
    fetch.type_check(table)
    assert fetch.body.return_value(table) == 0
    assert fetch.return_type(table).width == 16
    assert fetch.const_eval(table) is True

    table.add("__expected_return_type", VOID_TYPE)
    body = parse_function_body("return;")
    body.type_check(table)
    assert body.return_value(table) == "void"
    assert body.return_values(table) == ["void"]


@pytest.mark.parametrize("clone_method", ["deep_clone", "global_clone"])
def test_clones_isolate_global_bindings_and_nested_values(clone_method):
    table = SymbolTable()
    dtype = Type(
        TypeKind.ARRAY,
        width=2,
        sub_type=Type(TypeKind.ARRAY, width=2, sub_type=Type(TypeKind.BITS, width=8)),
    )
    global_var = Var("g", dtype, [[1, 2], [3, 4]], for_loop_iter=True)
    global_var.const_incompatible()
    table.add("g", global_var)
    clone = getattr(table, clone_method)()
    clone.get("g").value[0][0] = 9
    clone.add("new", Var("new", BOOL_TYPE, True))
    assert table.get("g").value == [[1, 2], [3, 4]]
    assert table.get("new") is None
    assert clone.get("g").type is dtype
    assert clone.get("g").for_loop_iter is True
    assert clone.get("g").const_eval is False


@pytest.mark.parametrize("clone_values", [True, False])
def test_deep_clone_always_isolates_local_and_global_struct_containers(clone_values):
    dtype = StructType("S", [Type(TypeKind.ARRAY, width=2, sub_type=BOOL_TYPE)], ["flags"])
    table = SymbolTable()
    table.add("global_state", Var("global_state", dtype, {"flags": [True, False]}))
    table.push(None)
    table.add("local_state", Var("local_state", dtype, {"flags": [True, False]}))
    clone = table.deep_clone(clone_values=clone_values)
    for name in ("global_state", "local_state"):
        clone.get(name).value["flags"][0] = False
        assert table.get(name).value["flags"] == [True, False]
        assert clone.get(name).type is dtype


def test_environment_builtins_are_independent_across_tables():
    builtin = Var("g", Type(TypeKind.ARRAY, width=1, sub_type=Type(TypeKind.BITS, width=8)), [[1]])
    hook = lambda: (32, 64)
    environment = IdlEnvironment(builtin_global_vars=(builtin,), possible_xlens_cb=hook)
    first = SymbolTable(environment)
    second = SymbolTable(environment)
    first.get("g").value[0][0] = 7
    assert builtin.value == [[1]]
    assert second.get("g").value == [[1]]
    assert first.deep_clone().possible_xlens == (32, 64)


def test_function_types_evaluate_against_cloned_global_bindings():
    table = SymbolTable()
    node = parse_isa(
        "%version: 1.0\nBits<8> Param = 7;\n"
        "function read_param { returns Bits<8> description { read } body { return Param; } }"
    )
    node.type_check(table)
    clone = table.deep_clone(clone_values=True)
    clone.get("Param").value = 9
    call = parse_expression("read_param()")
    assert call.value(table) == 7
    assert call.value(clone) == 9
    assert clone.get("read_param").func_def_ast is table.get("read_param").func_def_ast


def test_expression_with_huge_width_and_small_value_avoids_mask_allocation():
    table = SymbolTable()
    table.add("x", Var("x", Type(TypeKind.BITS, width=2**64), 7))
    expression = parse_expression("(x + 1) + 1")
    expression.type_check(table)
    assert expression.value(table) == 9
    assert Node.truncate(-9, 2**64, True) == -9
    assert Node.truncate(128, 8, True) == -128
    assert Node.truncate(-129, 8, True) == 127


@pytest.mark.parametrize("signed", [False, True])
def test_huge_width_truncation_preserves_partial_unknown_bits(signed):
    value = UnknownLiteral(known_value=3, unknown_mask=4)
    assert Node.truncate(value, 2**64, signed) is value
    known = UnknownLiteral(known_value=3, unknown_mask=0)
    assert Node.truncate(known, 2**64, signed) == 3


def test_isa_fetch_checks_in_isolated_body_scope():
    table = SymbolTable()
    table.add(
        "INSTR_ENC_WIDTH", Var("INSTR_ENC_WIDTH", Type(TypeKind.BITS, width=8).make_const(), 16)
    )
    node = parse_isa("%version: 1.0\nfetch { Bits<8> local = 1; return local; }")
    node.type_check(table)
    assert table.levels == 1
    assert table.get("local") is None
    assert node.fetch.const_eval(table) is True
    assert table.get("local") is None


def test_isa_rejects_multiple_fetch_blocks_before_body_checks():
    node = parse_isa("%version: 1.0\nfetch { return 0; }\nfetch { return 1; }")
    with pytest.raises(IdlTypeError, match="Multiple fetch blocks"):
        node.type_check(SymbolTable())


BITS8 = Type(TypeKind.BITS, width=8)


@pytest.mark.parametrize(
    ("text", "dtype", "value"),
    [
        ("a[u] = 7;", Type(TypeKind.ARRAY, width=2, sub_type=BITS8), [5, 6]),
        (
            "a[u][0] = 7;",
            Type(
                TypeKind.ARRAY,
                width=2,
                sub_type=Type(TypeKind.ARRAY, width=2, sub_type=BITS8),
            ),
            [[5, 6], [7, 8]],
        ),
        (
            "a[0][u] = 7;",
            Type(
                TypeKind.ARRAY,
                width=2,
                sub_type=Type(TypeKind.ARRAY, width=2, sub_type=BITS8),
            ),
            [[5, 6], [7, 8]],
        ),
    ],
)
def test_unknown_array_write_index_invalidates_root(text, dtype, value):
    table = SymbolTable()
    table.push(None)
    table.add("a", Var("a", dtype, value))
    table.add("u", Var("u", BITS8))
    node = parse_function_body(text)
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.execute(table)
    assert table.get("a").value is None


def test_unknown_bitfield_rhs_invalidates_root():
    table = SymbolTable()
    table.push(None)
    table.add("flags", Var("flags", BitfieldType("Flags", 8, ("LOW",), (range(8),)), 5))
    table.add("u", Var("u", BITS8))
    node = parse_function_body("flags.LOW = u;")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.execute(table)
    assert table.get("flags").value is None


def test_assignment_resolves_recreated_variable_binding():
    table = SymbolTable()
    table.push(None)
    table.add("x", Var("x", BITS8, 1))
    node = parse_function_body("x = x + 1;")
    node.type_check(table)
    node.children[0].execute(table)
    assert table.get("x").value == 2
    replacement = Var("x", BITS8, 3)
    table.add("x", replacement)
    node.children[0].execute(table)
    assert replacement.value == 4


def test_loop_body_redeclarations_and_repeated_evaluations_use_current_bindings():
    result = run_semantic_case(
        {
            "root": "function_body",
            "text": (
                "Bits<8> s = 0; for (Bits<8> i = 0; i < 3; i++) { "
                "Bits<8> x = 5; x = x + 1; s = s + x; } return s;"
            ),
            "return_type": "Bits<8>",
            "observe": {"return": True},
        }
    )
    assert result["ok"] is True
    assert result["return_value"] == {"known": True, "value": "18"}
    assert result["return_values"] == {"known": True, "value": ["18"]}


@pytest.mark.parametrize("width", [32, 64])
@pytest.mark.parametrize("value", [None, 0, 1])
def test_csr_bits_cast_uses_metadata_width_and_propagates_unknown(width, value):
    csr = SimpleNamespace(name="mockcsr", max_length=width, value=value)
    table = SymbolTable(IdlEnvironment(csrs=(csr,)))
    expression = parse_expression("$bits(CSR[mockcsr])")
    expression.type_check(table)
    assert expression.type(table).kind == TypeKind.BITS
    assert expression.type(table).width == width
    assert expression.const_eval(table) is (value is not None)
    if value is None:
        with pytest.raises(IdlValueUnknown):
            expression.value(table)
    else:
        assert expression.value(table) == value
    table.push(None)
    declaration = parse_function_body(f"Bits<{width}> tmp = $bits(CSR[mockcsr]);")
    declaration.type_check(table)
    if value is None:
        with pytest.raises(IdlValueUnknown):
            declaration.children[0].execute(table)
    else:
        declaration.children[0].execute(table)
    assert table.get("tmp").value == value


@pytest.mark.parametrize(
    "text",
    [
        "if (b) { s = 5; }",
        "if (false) { s = 3; } else if (b) { s = 5; }",
        "if (b) { if (true) { s = 5; } }",
        "if (b) { for (Bits<8> i = 0; i < 2; i++) { s = s + 1; } }",
    ],
)
def test_unknown_block_branches_invalidate_written_scalars(text):
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.push(None)
    table.add("s", Var("s", BITS8, 0))
    node = parse_function_body(text)
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get("s").value is None


def test_unknown_branch_invalidates_all_possible_bodies_not_unreachable_else():
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.push(None)
    table.add("s", Var("s", BITS8, 1))
    table.add("x", Var("x", BITS8, 2))
    node = parse_function_body("if (b) { s = 5; } else if (true) { s = 6; } else { x = 9; }")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get("s").value is None
    assert table.get("x").value == 2


def test_unknown_branch_invalidation_respects_local_shadowing():
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.push(None)
    outer = Var("s", BITS8, 7)
    table.add("s", outer)
    node = parse_function_body("if (b) { Bits<8> s = 3; s = 5; }")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get("s") is outer
    assert outer.value == 7
    assert table.levels == 2


def test_unknown_branch_invalidates_nested_array_without_evaluating_index():
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.push(None)
    table.add("u", Var("u", BITS8))
    table.add(
        "a",
        Var(
            "a",
            Type(
                TypeKind.ARRAY,
                width=2,
                sub_type=Type(TypeKind.ARRAY, width=2, sub_type=BITS8),
            ),
            [[1, 2], [3, 4]],
        ),
    )
    node = parse_function_body("if (b) { a[u][0] = 5; }")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get("a").value is None


@pytest.mark.parametrize("condition", ["true", "false"])
def test_known_block_branch_executes_only_taken_body(condition):
    table = SymbolTable()
    table.push(None)
    table.add("s", Var("s", BITS8, 0))
    node = parse_function_body(f"if ({condition}) {{ s = 5; }} else {{ s = 7; }}")
    node.type_check(table)
    node.children[0].execute(table)
    assert table.get("s").value == (5 if condition == "true" else 7)


def test_unknown_block_return_analysis_never_fabricates_definite_branch_write():
    result = run_semantic_case(
        {
            "root": "function_body",
            "text": "Bits<8> s = 0; if (b) { s = 5; } return s;",
            "setup": {"vars": [{"name": "b", "type": "Boolean"}]},
            "return_type": "Bits<8>",
            "observe": {"return": True, "symbols": ["s"]},
        }
    )
    assert result["ok"] is True
    assert result["return_value"]["known"] is False
    assert result["return_values"]["known"] is False
    assert result["symbols"]["s"]["value"]["known"] is False


def test_unknown_block_literal_return_alternatives_are_preserved():
    result = run_semantic_case(
        {
            "root": "function_body",
            "text": "if (b) { return 1; } else { return 2; }",
            "setup": {"vars": [{"name": "b", "type": "Boolean"}]},
            "return_type": "Bits<8>",
            "observe": {"return": True},
        }
    )
    assert result["ok"] is True
    assert result["return_values"] == {"known": True, "value": ["1", "2"]}


@pytest.mark.parametrize("condition", ["true", "b", "false"])
@pytest.mark.parametrize("builtin", [True, False])
def test_conditional_runtime_calls_raise_unknown_not_internal(condition, builtin):
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    declaration = (
        "builtin function action { arguments Bits<8> c description { runtime } }"
        if builtin
        else "function action { arguments Bits<8> c description { runtime } body { } }"
    )
    parse_isa("%version: 1.0\n" + declaration).type_check(table)
    table.push(None)
    table.add("__expected_return_type", BITS8)
    node = parse_function_body(f"action(1) if ({condition}); return 4;")
    node.type_check(table)
    if condition == "false":
        assert node.return_value(table) == 4
    else:
        with pytest.raises(IdlValueUnknown):
            node.return_value(table)


@pytest.mark.parametrize("condition", ["true", "b", "false"])
def test_conditional_calls_invalidate_aggregate_arguments_and_written_globals(condition):
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.add("counter", Var("counter", BITS8, 5))
    table.add("unrelated", Var("unrelated", BITS8, 9))
    parse_isa(
        "%version: 1.0\n"
        "function action { arguments Bits<8> values[2] description { mutation } "
        "body { values[0] = 7; counter = 8; } }"
    ).type_check(table)
    table.push(None)
    table.add("__expected_return_type", BITS8)
    table.add("values", Var("values", Type(TypeKind.ARRAY, width=2, sub_type=BITS8), [1, 2]))
    local_counter = Var("counter", BITS8, 42)
    table.add("counter", local_counter)
    node = parse_function_body(f"action(values) if ({condition}); return 4;")
    node.type_check(table)
    if condition == "false":
        assert node.return_value(table) == 4
        assert table.get("values").value == [1, 2]
        assert table.get_global("counter").value == 5
    else:
        with pytest.raises(IdlValueUnknown):
            node.return_value(table)
        assert table.get("values").value is None
        assert table.get_global("counter").value is None
    assert local_counter.value == 42
    assert table.get_global("unrelated").value == 9


def test_unknown_call_invalidates_global_written_by_range_assignment():
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.add("counter", Var("counter", BITS8, 5))
    parse_isa(
        "%version: 1.0\n"
        "function action { description { range write } body { counter[3:0] = 4'd1; } }"
    ).type_check(table)
    table.push(None)
    node = parse_function_body("action() if (b);")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get_global("counter").value is None


def test_unknown_call_does_not_invalidate_value_copied_scalar_argument():
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.add("c", Var("c", BITS8, 3))
    parse_isa(
        "%version: 1.0\n"
        "function action { arguments Bits<8> c description { local } body { c = 9; } }"
    ).type_check(table)
    table.push(None)
    node = parse_function_body("action(c) if (b);")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get("c").value == 3


@pytest.mark.parametrize("condition", ["true", "b"])
def test_conditional_call_never_mutates_runtime_global_argument(condition):
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    parse_isa(
        "%version: 1.0\n"
        "function action { arguments Bits<8> values[2] description { mutation } "
        "body { values[0] = 7; } }"
    ).type_check(table)
    table.push(None)
    contents = [1, 2]
    table.add(
        "registers",
        Var(
            "registers",
            Type(
                TypeKind.ARRAY,
                width=2,
                sub_type=BITS8,
                qualifiers=(Qualifier.GLOBAL,),
            ),
            contents,
        ),
    )
    node = parse_function_body(f"action(registers) if ({condition});")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get("registers").value is contents
    assert contents == [1, 2]


def test_call_invalidation_follows_transitive_globals_without_recursive_execution():
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.add("counter", Var("counter", BITS8, 5))
    table.add("unrelated", Var("unrelated", BITS8, 9))
    parse_isa(
        "%version: 1.0\n"
        "function helper { description { mutation } body { counter = 8; } }\n"
        "function action { description { transit } body { helper(); } }\n"
    ).type_check(table)
    table.push(None)
    node = parse_function_body("action() if (b);")
    node.type_check(table)
    with pytest.raises(IdlValueUnknown):
        node.children[0].execute(table)
    assert table.get_global("counter").value is None
    assert table.get_global("unrelated").value == 9


@pytest.mark.parametrize(
    "name",
    [
        "softfloat_approxRecip_1k0s",
        "softfloat_approxRecip_1k1s",
        "softfloat_approxRecipSqrt_1k0s",
        "softfloat_approxRecipSqrt_1k1s",
    ],
)
def test_genuine_fp_lookup_table_global_registration_uses_declared_array_type(name):
    path = Path(__file__).resolve().parents[3] / "spec/std/isa/isa/fp.idl"
    source = path.read_text()
    start = source.index(f"Bits<16> {name}[16] = [")
    declaration = source[start : source.index("];", start) + 2]
    table = SymbolTable()
    node = parse_isa("%version: 1.0\n" + declaration)
    node.add_global_symbols(table)
    assert table.get(name).type.width == 16
    assert table.get(name).type.sub_type.width == 16
    if name.endswith("1k1s"):
        with pytest.raises(IdlTypeError, match="Array elements must be identical"):
            node.type_check(table)
    else:
        node.type_check(table)


def test_homogeneous_boolean_array_initializer_retains_existing_semantics():
    table = SymbolTable()
    table.push(None)
    node = parse_function_body("Boolean values[3] = [true, false, true];")
    node.type_check(table)
    action = node.children[0].action
    action.add_symbol(table)
    assert table.get("values").value == [True, False, True]


@pytest.mark.parametrize(
    "text",
    [
        "Bits<16> values[2] = [1, true];",
        "Boolean values[2] = [true, 1];",
        "Bits<16> values[2] = [1, 7, 255];",
    ],
)
def test_array_initializer_rejects_incompatible_types_and_lengths(text):
    table = SymbolTable()
    table.push(None)
    with pytest.raises(IdlTypeError):
        parse_function_body(text).type_check(table)


def test_standalone_array_literal_rejects_incompatible_kinds():
    with pytest.raises(IdlTypeError, match="Array elements must be identical"):
        parse_expression("[1, true]").type_check(SymbolTable())


@pytest.mark.parametrize(
    "text",
    ["Bits<16> values[3] = [1, 7, 255];", "Bits<16> values[3] = ([1, 7, 255]);"],
)
def test_global_registration_is_separate_from_array_rhs_typechecking(text):
    table = SymbolTable()
    node = parse_isa("%version: 1.0\n" + text)
    node.add_global_symbols(table)
    assert table.get("values").type.sub_type.width == 16
    with pytest.raises(IdlTypeError, match="Array elements must be identical"):
        node.type_check(table)


def test_argument_dependent_return_and_argument_types_bind_parameters_in_order():
    table = SymbolTable()
    node = parse_isa(
        "%version: 1.0\n"
        "function zeros { returns Bits<N> arguments Bits<8> N description { zeros } "
        "body { return 0; } }\n"
        "function width { returns Bits<16> arguments Bits<8> N, Bits<N> x "
        "description { dependent } body { return $width(x); } }\n"
    )
    node.type_check(table)
    for size in (8, 16, 8):
        assert parse_expression(f"zeros({size})").type(table).width == size
        assert parse_expression(f"zeros({size})").value(table) == 0
        call = parse_expression(f"width({size}, 1)")
        call.type_check(table)
        assert call.value(table) == size


@pytest.mark.parametrize("text", ["Bits<8> x = true;", "Boolean x = 1;"])
def test_explicit_isa_check_rejects_registered_incompatible_global_rhs(text):
    table = SymbolTable()
    node = parse_isa("%version: 1.0\n" + text)
    node.add_global_symbols(table)
    assert isinstance(table.get("x"), Var)
    with pytest.raises(IdlTypeError, match="Incompatible type"):
        node.type_check(table)


def test_duplicate_source_global_constants_are_rejected():
    with pytest.raises(IdlTypeError, match="already declared in this scope"):
        parse_isa("%version: 1.0\nBits<8> K = 1;\nBits<8> K = 2;").add_global_symbols(SymbolTable())


@pytest.mark.parametrize("freeze", [False, True])
def test_unknown_calls_invalidate_transitive_and_opaque_global_writes(freeze):
    table = SymbolTable()
    table.add("b", Var("b", BOOL_TYPE))
    table.add("counter", Var("counter", BITS8, 5))
    table.add("other", Var("other", BITS8, 6))
    table.add("P", Var("P", BITS8, 7, param=True))
    table.add("C", Var("C", Type(TypeKind.BITS, width=8, qualifiers=(Qualifier.CONST,)), 8))
    parse_isa(
        "%version: 1.0\n"
        "builtin function opaque { description { runtime } }\n"
        "function inner { description { inner } body { counter = 1; } }\n"
        "function outer { description { outer } body { inner(); } }\n"
        "function hidden { description { hidden } body { opaque(); } }"
    ).type_check(table)
    if freeze:
        table.freeze_globals()
        table = table.global_clone()
    table.push(None)
    table.add("__expected_return_type", BITS8)

    for call, cleared in (("outer", {"counter"}), ("hidden", {"counter", "other"})):
        caller = table.deep_clone()
        caller.get_global("counter").value = 5
        node = parse_function_body(f"{call}() if (b); return 4;")
        node.type_check(caller)
        with pytest.raises(IdlValueUnknown):
            node.return_value(caller)
        for name, value in (("counter", 5), ("other", 6), ("P", 7), ("C", 8)):
            expected = None if name in cleared else value
            assert caller.get_global(name).value == expected
        assert table.get_global("counter").value == 5


@pytest.mark.parametrize("freeze", [False, True])
def test_function_return_values_are_reused_only_for_equal_globals_and_arguments(freeze):
    table = SymbolTable()
    table.add("g", Var("g", BITS8, 3))
    table.add("u", Var("u", BITS8))
    parse_isa(
        "%version: 1.0\n"
        "function scaled { returns Bits<8> arguments Bits<8> x description { scaled } "
        "body { return x + g; } }\n"
        "function guarded { returns Bits<8> description { guarded } body { "
        "if (u == 0) { return 1; } return 2; } }"
    ).type_check(table)
    if freeze:
        table.freeze_globals()
        table = table.global_clone()
    table.push(None)
    table.add("__expected_return_type", BITS8)
    definition = table.get("scaled").func_def_ast
    calls = []
    original = type(definition.body).return_value

    def counting(body, symtab):
        calls.append(body)
        return original(body, symtab)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(type(definition.body), "return_value", counting)
        assert parse_expression("scaled(1)").value(table) == 4
        assert parse_expression("scaled(1)").value(table.deep_clone()) == 4
        assert len(calls) == 1
        assert parse_expression("scaled(2)").value(table) == 5
        assert len(calls) == 2
        changed = table.deep_clone()
        changed.get_global("g").value = 10
        assert parse_expression("scaled(1)").value(changed) == 11
        assert len(calls) == 3
        unknown = table.deep_clone()
        unknown.get_global("g").value = None
        for _ in range(2):
            with pytest.raises(IdlValueUnknown):
                parse_expression("scaled(1)").value(unknown)
        assert len(calls) == 4
        for _ in range(2):
            with pytest.raises(IdlValueUnknown):
                parse_expression("guarded()").value(table)
        assert len(calls) == 5
        known = table.deep_clone()
        known.get_global("u").value = 0
        assert parse_expression("guarded()").value(known) == 1


@pytest.mark.parametrize(
    ("definitions", "dtype_name", "initial", "expected", "function"),
    [
        (
            (
                "struct S { Bits<8> x; }\n"
                "function mutate { returns Bits<8> arguments S s description { mutate } "
                "body { s.x = 1; return 2; } }\n"
                "function wrapper { returns Bits<8> arguments S s description { wrapper } "
                "body { return mutate(s); } }"
            ),
            "S",
            {"x": 0},
            {"x": 1},
            "wrapper",
        ),
        (
            (
                "function mutate { returns Bits<8> arguments Bits<8> a[2] "
                "description { mutate } body { a[0] = 1; return 2; } }"
            ),
            None,
            [0, 0],
            [1, 0],
            "mutate",
        ),
    ],
)
def test_return_value_cache_does_not_skip_parameter_mutations(
    definitions, dtype_name, initial, expected, function
):
    table = SymbolTable()
    parse_isa("%version: 1.0\n" + definitions).type_check(table)
    dtype = (
        table.get(dtype_name)
        if dtype_name is not None
        else Type(TypeKind.ARRAY, width=2, sub_type=BITS8)
    )
    table.push(None)
    table.add("__expected_return_type", BITS8)
    first, second = initial.copy(), initial.copy()
    table.add("first", Var("first", dtype, first))
    table.add("second", Var("second", dtype, second))

    assert parse_expression(f"{function}(first)").value(table) == 2
    assert parse_expression(f"{function}(second)").value(table) == 2
    assert first == expected
    assert second == expected
