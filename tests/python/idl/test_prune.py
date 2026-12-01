# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import pytest

from .passes_helpers import run_synthetic_case

FIELDS = ("id", "root", "text", "setup", "return_type", "target", "passes", "expected")


def _check(row):
    case = dict(zip(FIELDS, row, strict=True))
    assert run_synthetic_case(case)["passes"] == case["expected"]


# (id, root, text, setup, return type, target function, passes, expected)
PRUNE_CASES = [
    (
        "prune_forced_type",
        "expression",
        "true ? 4'b0 : 5'b1",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "5'd0"}}},
    ),
    (
        "prune_forced_type_nested",
        "expression",
        "true ? 4'b0 : (5'b1 * 1)",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "5'd0"}}},
    ),
    (
        "prune_forced_type_nested_multiply",
        "expression",
        "false ? 5'b0 : 4'b1 * 1",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "5'1"}}},
    ),
    (
        "prune_forced_type_nested_divide",
        "expression",
        "false ? 5'b0 : 4'b1 / 1",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "5'1"}}},
    ),
    (
        "prune_forced_type_nested_add",
        "expression",
        "false ? 5'b0 : 4'b1 + 1",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "5'2"}}},
    ),
    (
        "prune_forced_type_nested_subtract",
        "expression",
        "false ? 5'b0 : 4'b1 - 1",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "5'0"}}},
    ),
    (
        "prune_forced_type_nested_and",
        "expression",
        "false ? 5'b0 : 4'b1 & 1",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "5'1"}}},
    ),
    (
        "prune_forced_type_nested_or",
        "expression",
        "false ? 5'b0 : 4'b1 | 1",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "5'1"}}},
    ),
    (
        "prune_forced_type_negative_value",
        "expression",
        "false ? 4'sb0 : -(8'sd1)",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "8'sd-1"}}},
    ),
    (
        "prune_function_body_negative_return_value",
        "function_body",
        "if (false) { return 1; } return -(64'sd1);",
        {"possible_xlens": [32, 64]},
        "signed Bits<64>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {"ast_class": "FunctionBodyAst", "to_idl": "\nreturn 64'sd-1;"},
            }
        },
    ),
    (
        "prune_ternary",
        "expression",
        "(true) ? {1'b1, {31{1'b0}}} : {1'b1, {63{1'b0}}}",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "64'h80000000"}}},
    ),
    (
        "prune_ternary_unknown_bits",
        "expression",
        "(true) ? {1'b1, {31{1'bx}}} : {1'b1, {63{1'b0}}}",
        None,
        None,
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "ConcatenationExpressionAst",
                    "to_idl": "{32'0,1'b1,{31{1'bx}}}",
                },
            }
        },
    ),
    (
        "prune_nested_ternary_type_coercion",
        "expression",
        "true ? (false ? 8'b0 : 16'b1) : 32'd2",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "32'd1"}}},
    ),
    (
        "prune_complex_concatenation",
        "expression",
        "true ? {1'b1, {7{1'b0}}} : {1'b0, {15{1'b1}}}",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "16'128"}}},
    ),
    (
        "prune_arithmetic_known_values",
        "expression",
        "true ? (5 `+ 3) : (10 - 2)",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "4'8"}}},
    ),
    (
        "prune_logical_operations",
        "expression",
        "true ? (true && false) : (true || false)",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "FalseExpressionAst", "to_idl": "false"}}},
    ),
    (
        "prune_bitwise_operations",
        "expression",
        "true ? (8'hFF & 8'h0F) : (8'hAA | 8'h55)",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "8'15"}}},
    ),
    (
        "prune_shift_operations",
        "expression",
        "true ? (8'h01 << 3) : (8'h80 >> 3)",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "8'8"}}},
    ),
    (
        "prune_comparison_operations",
        "expression",
        "true ? (5 > 3) : (2 < 1)",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "TrueExpressionAst", "to_idl": "true"}}},
    ),
    (
        "prune_nested_if_statements",
        "function_body",
        "if (true) { if (false) { return 1; } else { return 2; } }",
        None,
        "Bits<32>",
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "FunctionBodyAst", "to_idl": "return 2;"}}},
    ),
    (
        "prune_unknown_condition_preserved",
        "expression",
        "unknown_var ? 1 : 2",
        {"vars": [{"name": "unknown_var", "type": "Bits<unknown>"}]},
        None,
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "TernaryOperatorExpressionAst",
                    "to_idl": "unknown_var ? 1 : 2",
                },
            }
        },
    ),
    (
        "prune_csr_known_field",
        "function_body",
        "if (CSR[mockcsr].ONE == 1) { return 1; }",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "FunctionBodyAst", "to_idl": "return 1;"}}},
    ),
    (
        "prune_csr_unknown_field",
        "function_body",
        "if (CSR[mockcsr].UNKNOWN == 1) { return 1; }",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "if ((CSR[mockcsr].UNKNOWN == 1)) { return 1;} ",
                },
            }
        },
    ),
    (
        "prune_csr_field_assignment",
        "function_body",
        "CSR[mockcsr].UNKNOWN = CSR[mockcsr].ONE;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {"ast_class": "FunctionBodyAst", "to_idl": "CSR[mockcsr].UNKNOWN = 16'1;"},
            }
        },
    ),
    (
        "prune_unknown_csr_bits_cast",
        "function_body",
        "Bits<32> tmp = $bits(CSR[mockcsr]);",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> tmp = $bits(CSR[mockcsr]);",
                },
            }
        },
    ),
    (
        "prune_known_csr_bits_cast",
        "function_body",
        "Bits<32> tmp = $bits(CSR[mockcsr2]);",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {"ast_class": "FunctionBodyAst", "to_idl": "Bits<32> tmp = 32'1;"},
            }
        },
    ),
    (
        "prune_multiple_known_csr_fields",
        "function_body",
        "if (CSR[testcsr].FIELD1 == 1 && CSR[testcsr].FIELD2 == 2) { return 1; }",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "FunctionBodyAst", "to_idl": "return 1;"}}},
    ),
    (
        "prune_preserves_unknown_csr_field",
        "function_body",
        "if (CSR[testcsr].FIELD3 == 1) { return 1; }",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "if ((CSR[testcsr].FIELD3 == 1)) { return 1;} ",
                },
            }
        },
    ),
    (
        "prune_type_width_mismatch",
        "expression",
        "true ? 4'b1111 : 8'b00000000",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "8'd15"}}},
    ),
    (
        "prune_complex_expression_tree",
        "expression",
        "true ? (false ? 1 : (true ? 2 : 3)) : 4",
        None,
        None,
        None,
        ["prune"],
        {"prune": {"ok": True, "value": {"ast_class": "IntLiteralAst", "to_idl": "3'd2"}}},
    ),
    (
        "prune_if_body_does_not_leak_assignments",
        "function_body",
        "Bits<32> a = 10; if (CSR[mockcsr].UNKNOWN == 1) { a = 0xdeadbeef; } Bits<32> result = a;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> a = 10;\nif ((CSR[mockcsr].UNKNOWN == 1)) { a = 0xdeadbeef;} \nBits<32> result = a;",
                },
            }
        },
    ),
    (
        "prune_conditional_statement_does_not_leak_assignment",
        "function_body",
        "Bits<32> a = 10; a = 0xdeadbeef if (CSR[mockcsr].UNKNOWN == 1); Bits<32> result = a;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> a = 10;\na = 0xdeadbeef if (((CSR[mockcsr].UNKNOWN == 1)));\nBits<32> result = a;",
                },
            }
        },
    ),
    (
        "prune_for_loop_does_not_leak_assignments",
        "function_body",
        "Bits<32> a = 10; for (Bits<8> i = 0; i < 4; i++) { a = i; } Bits<32> result = a;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> a = 10;\nfor (Bits<8> i = 0; (i < 4); i++) {a = i;}\nBits<32> result = a;",
                },
            }
        },
    ),
    (
        "prune_ary_range_assignment_does_not_leak",
        "function_body",
        "Bits<32> vec = 0; if (CSR[mockcsr].UNKNOWN == 1) { vec[7:0] = 0xff; } Bits<32> result = vec;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> vec = 0;\nif ((CSR[mockcsr].UNKNOWN == 1)) { vec[7:0] = 0xff;} \nBits<32> result = vec;",
                },
            }
        },
    ),
    (
        "prune_ary_range_assignment_execute_updates_value",
        "function_body",
        "Bits<32> vec = 0x12340000; if (CSR[mockcsr].ONE == 1) { vec[7:0] = 0xab; } Bits<32> result = vec + 0;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> vec = 0x12340000;\nvec[7:0] = 0xab;\nBits<32> result = 32'h123400ab;",
                },
            }
        },
    ),
    (
        "prune_post_increment_does_not_leak",
        "function_body",
        "Bits<32> result = 0; for (Bits<8> i = 0; i < 4; i++) { result = i; } Bits<32> final = result;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> result = 0;\nfor (Bits<8> i = 0; (i < 4); i++) {result = i;}\nBits<32> final = result;",
                },
            }
        },
    ),
    (
        "prune_post_decrement_does_not_leak",
        "function_body",
        "Bits<32> result = 0; for (Bits<8> i = 3; i > 0; i--) { result = i; } Bits<32> final = result;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> result = 0;\nfor (Bits<8> i = 3; (i > 0); i--) {result = i;}\nBits<32> final = result;",
                },
            }
        },
    ),
    (
        "prune_multiple_assignments_unknown_branch_do_not_leak",
        "function_body",
        "Bits<32> a = 1; Bits<32> b = 2; if (CSR[mockcsr].UNKNOWN == 1) { a = 10; b = 20; } Bits<32> result_a = a; Bits<32> result_b = b;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> a = 1;\nBits<32> b = 2;\nif ((CSR[mockcsr].UNKNOWN == 1)) { a = 10;b = 20;} \nBits<32> result_a = a;\nBits<32> result_b = b;",
                },
            }
        },
    ),
    (
        "prune_multiple_conditional_modifiers_do_not_leak",
        "function_body",
        "Bits<32> result = 0; result = 0x1111 if (CSR[mockcsr].UNKNOWN == 1); result = 0x2222 if (CSR[mockcsr].UNKNOWN == 2); Bits<32> final = result;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> result = 0;\nresult = 0x1111 if (((CSR[mockcsr].UNKNOWN == 1)));\nresult = 0x2222 if (((CSR[mockcsr].UNKNOWN == 2)));\nBits<32> final = result;",
                },
            }
        },
    ),
    (
        "prune_for_loop_nested_unknown_if_does_not_leak",
        "function_body",
        "Bits<32> result = 0; if (CSR[mockcsr].UNKNOWN == 1) { for (Bits<8> i = 0; i < 4; i++) { result = 1; } } Bits<32> final = result;",
        {
            "csrs": [
                {
                    "address": 768,
                    "fields": [
                        {"lsb": 0, "name": "ONE", "value": 1, "width": 16},
                        {"lsb": 16, "name": "UNKNOWN", "width": 16},
                    ],
                    "length": 32,
                    "name": "mockcsr",
                },
                {
                    "address": 769,
                    "fields": [{"name": "ONE", "value": 1, "width": 32}],
                    "length": 32,
                    "name": "mockcsr2",
                    "value": 1,
                },
                {
                    "address": 770,
                    "fields": [
                        {"lsb": 0, "name": "FIELD1", "value": 1, "width": 8},
                        {"lsb": 8, "name": "FIELD2", "value": 2, "width": 8},
                        {"lsb": 16, "name": "FIELD3", "width": 16},
                    ],
                    "length": 32,
                    "name": "testcsr",
                },
            ],
            "possible_xlens": [32, 64],
        },
        "Bits<32>",
        None,
        ["prune"],
        {
            "prune": {
                "ok": True,
                "value": {
                    "ast_class": "FunctionBodyAst",
                    "to_idl": "Bits<32> result = 0;\nif ((CSR[mockcsr].UNKNOWN == 1)) { for (Bits<8> i = 0; (i < 4); i++) {result = 1;}} \nBits<32> final = result;",
                },
            }
        },
    ),
]


@pytest.mark.parametrize("row", PRUNE_CASES, ids=[row[0] for row in PRUNE_CASES])
def test_prune(row):
    _check(row)
