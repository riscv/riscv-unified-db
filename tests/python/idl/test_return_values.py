# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import pytest

from udb.idl.parser import parse
from udb.idl.symbols import SymbolTable, Var
from udb.idl.types import Type, TypeKind

from .passes_helpers import _observations, run_synthetic_case

FIELDS = ("id", "root", "text", "setup", "return_type", "target", "passes", "expected")


def _check(row):
    case = dict(zip(FIELDS, row, strict=True))
    assert run_synthetic_case(case)["passes"] == case["expected"]


# (id, root, text, setup, return type, target function, passes, expected)
RETURN_VALUES_CASES = [
    (
        "return_values_empty",
        "function_body",
        "",
        {
            "vars": [
                {"name": "a", "type": "Boolean"},
                {"name": "b", "type": "Boolean"},
                {"name": "c", "type": "Boolean"},
            ]
        },
        "Bits<8>",
        None,
        ["return_values"],
        {"return_values": {"ok": True, "value": []}},
    ),
    (
        "return_values_direct",
        "function_body",
        "return 1;",
        {
            "vars": [
                {"name": "a", "type": "Boolean"},
                {"name": "b", "type": "Boolean"},
                {"name": "c", "type": "Boolean"},
            ]
        },
        "Bits<8>",
        None,
        ["return_values"],
        {"return_values": {"ok": True, "value": [{"conditions": [], "expression": "1"}]}},
    ),
    (
        "return_values_if_without_else",
        "function_body",
        "if (a) { return 1; }",
        {
            "vars": [
                {"name": "a", "type": "Boolean"},
                {"name": "b", "type": "Boolean"},
                {"name": "c", "type": "Boolean"},
            ]
        },
        "Bits<8>",
        None,
        ["return_values"],
        {"return_values": {"ok": True, "value": [{"conditions": ["a"], "expression": "1"}]}},
    ),
    (
        "return_values_if_else",
        "function_body",
        "if (a) { return 1; } else { return 2; }",
        {
            "vars": [
                {"name": "a", "type": "Boolean"},
                {"name": "b", "type": "Boolean"},
                {"name": "c", "type": "Boolean"},
            ]
        },
        "Bits<8>",
        None,
        ["return_values"],
        {
            "return_values": {
                "ok": True,
                "value": [
                    {"conditions": ["a"], "expression": "1"},
                    {"conditions": ["!a"], "expression": "2"},
                ],
            }
        },
    ),
    (
        "return_values_else_if",
        "function_body",
        "if (a) { return 1; } else if (b) { return 2; } else { return 3; }",
        {
            "vars": [
                {"name": "a", "type": "Boolean"},
                {"name": "b", "type": "Boolean"},
                {"name": "c", "type": "Boolean"},
            ]
        },
        "Bits<8>",
        None,
        ["return_values"],
        {
            "return_values": {
                "ok": True,
                "value": [
                    {"conditions": ["a"], "expression": "1"},
                    {"conditions": ["!a", "b"], "expression": "2"},
                    {"conditions": ["!a", "!b"], "expression": "3"},
                ],
            }
        },
    ),
    (
        "return_values_nested_conditions",
        "function_body",
        "if (a) { if (b) { return 1; } else { return 2; } } else { return 3; }",
        {
            "vars": [
                {"name": "a", "type": "Boolean"},
                {"name": "b", "type": "Boolean"},
                {"name": "c", "type": "Boolean"},
            ]
        },
        "Bits<8>",
        None,
        ["return_values"],
        {
            "return_values": {
                "ok": True,
                "value": [
                    {"conditions": ["a", "b"], "expression": "1"},
                    {"conditions": ["a", "!b"], "expression": "2"},
                    {"conditions": ["!a"], "expression": "3"},
                ],
            }
        },
    ),
    (
        "return_values_ternary",
        "function_body",
        "return a ? 1 : 2;",
        {
            "vars": [
                {"name": "a", "type": "Boolean"},
                {"name": "b", "type": "Boolean"},
                {"name": "c", "type": "Boolean"},
            ]
        },
        "Bits<8>",
        None,
        ["return_values"],
        {
            "return_values": {
                "ok": True,
                "value": [
                    {"conditions": ["a"], "expression": "1"},
                    {"conditions": ["!a"], "expression": "2"},
                ],
            }
        },
    ),
    (
        "return_values_sequential",
        "function_body",
        "return 1; return 2 if (c);",
        {
            "vars": [
                {"name": "a", "type": "Boolean"},
                {"name": "b", "type": "Boolean"},
                {"name": "c", "type": "Boolean"},
            ]
        },
        "Bits<8>",
        None,
        ["return_values"],
        {
            "return_values": {
                "ok": True,
                "value": [
                    {"conditions": [], "expression": "1"},
                    {"conditions": ["c"], "expression": "2"},
                ],
            }
        },
    ),
]


@pytest.mark.parametrize("row", RETURN_VALUES_CASES, ids=[row[0] for row in RETURN_VALUES_CASES])
def test_return_values(row):
    _check(row)


def test_passes_do_not_change_the_tree_or_symbol_table():
    symtab = SymbolTable()
    symtab.add("unknown", Var("unknown", Type(TypeKind.BOOLEAN)))
    node = parse("if (unknown) { return 1; } else { return 2; }", "function_body")
    original = node.to_h()
    result = _observations(
        node, symtab, {"passes": ("return_values", "prune", "reachable_exceptions")}
    )
    assert result["return_values"] == {
        "ok": True,
        "value": [
            {"expression": "1", "conditions": ["unknown"]},
            {"expression": "2", "conditions": ["!unknown"]},
        ],
    }
    assert result["reachable_exceptions"] == {"ok": True, "value": {"mask": 0, "codes": []}}
    assert node.to_h() == original
    assert symtab.get("unknown").value is None
    assert symtab.levels == 1
