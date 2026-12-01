# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Exception closures must preserve implicit writes and argument specialization."""

import pytest

from udb.idl import parse
from udb.idl.passes import reachable_exceptions, reachable_functions
from udb.idl.symbols import SymbolTable, Var
from udb.idl.types import Type, TypeKind


def _environment(text):
    tree = parse("%version: 1.0\n" + text, "isa")
    symtab = SymbolTable()
    tree.add_global_symbols(symtab)
    return symtab


def test_recursive_shared_cache_contains_complete_closures_for_every_vertex():
    symtab = _environment(
        "function leaf { description { leaf } body {} }"
        "function a { description { a } body { b(); } }"
        "function b { description { b } body { a(); leaf(); } }"
    )
    cache = {}
    assert {
        fn.name for fn in reachable_functions(parse("a()", "expression"), symtab, cache=cache)
    } == {
        "a",
        "b",
        "leaf",
    }
    assert {
        fn.name for fn in reachable_functions(parse("b()", "expression"), symtab, cache=cache)
    } == {
        "a",
        "b",
        "leaf",
    }
    assert sorted(sorted(fn.name for fn in closure) for closure in cache.values()) == [
        ["a", "b", "leaf"],
        ["a", "b", "leaf"],
        ["leaf"],
    ]


def test_recursive_exception_closures_do_not_cache_partial_sentinels():
    symtab = _environment(
        "function a { description { a } body { b(); raise(1); } }"
        "function b { description { b } body { a(); raise_precise(4); } }"
    )
    cache = {}
    assert reachable_exceptions(parse("a()", "expression"), symtab, cache=cache) == 18
    assert reachable_exceptions(parse("b()", "expression"), symtab, cache=cache) == 18
    assert list(cache.values()) == [18, 18]


def test_exception_call_nested_in_expression_and_false_branch_are_analyzed():
    symtab = SymbolTable()
    tree = parse("if (false) { raise(0); } else { return 1 + raise(4); }", "function_body")
    assert reachable_exceptions(tree, symtab) == 16


def test_long_transitive_chains_do_not_depend_on_python_recursion_depth():
    count = 300
    symtab = _environment(
        "\n".join(
            f"function f{index} {{ description {{ f{index} }} body {{ "
            + (f"f{index + 1}();" if index < count - 1 else "")
            + " } }"
            for index in range(count)
        )
    )
    cache = {}
    functions = reachable_functions(parse("f0()", "expression"), symtab, cache=cache)
    assert {function.name for function in functions} == {f"f{index}" for index in range(count)}
    assert len(cache) == count


def test_loop_initializer_preserves_outer_known_argument():
    symtab = _environment(
        """
        function entry {
          arguments Bits<8> i
          description { entry }
          body {
            for (Bits<8> i = 0; i < 4; i++) { i = i + 1; }
            if (i == 9) { yes(); } else { no(); }
          }
        }
        function yes { description { yes } body {} }
        function no { description { no } body {} }
        """
    )
    assert {
        function.name for function in reachable_functions(parse("entry(9)", "expression"), symtab)
    } == {"entry", "yes"}


SOURCE = """
%version: 1.0
function walk {
  arguments Bits<8> op
  description { Read or write an implicit page-table entry. }
  body { if (op == 0) { raise(5); } else { raise(7); } }
}
function read_with_implicit_write {
  description { A read may update a page-table entry. }
  body { walk(0); walk(1); }
}
function read_without_implicit_write {
  description { The write is statically excluded. }
  body { walk(0); if (false) { walk(1); } }
}
"""


@pytest.mark.parametrize("first", [0, 1])
def test_exception_cache_keeps_distinct_scalar_argument_contexts(first):
    table = SymbolTable()
    parse(SOURCE, "isa").add_global_symbols(table)
    cache = {}
    assert reachable_exceptions(parse(f"walk({first})", "expression"), table, cache=cache) == (
        1 << (5 if first == 0 else 7)
    )
    assert reachable_exceptions(
        parse("read_with_implicit_write()", "expression"), table, cache=cache
    ) == (1 << 5) | (1 << 7)
    assert (
        reachable_exceptions(
            parse("read_without_implicit_write()", "expression"), table, cache=cache
        )
        == 1 << 5
    )


@pytest.mark.parametrize("gate", [None, True, False])
def test_repeated_unknown_guard_analysis_uses_current_owned_binding(gate):
    table = SymbolTable()
    table.add("gate", Var("gate", Type(TypeKind.BOOLEAN), gate))
    node = parse(
        "raise(5); Boolean adue; adue=gate; if(adue){raise(7);}",
        "function_body",
    )
    before = node.to_idl()
    expected = (1 << 5) | (0 if gate is False else 1 << 7)
    cache = {}
    for _ in range(2):
        context = table.deep_clone()
        assert reachable_exceptions(node, context, cache=cache) == expected
        assert context.get("adue") is None
        assert context.get("gate").value is gate
    assert table.get("adue") is None
    assert node.to_idl() == before
