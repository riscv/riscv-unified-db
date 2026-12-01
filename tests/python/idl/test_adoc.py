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
ADOC_CASES = [
    (
        "adoc_integer",
        "expression",
        "8'hff",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "8'hff"}},
    ),
    (
        "adoc_boolean",
        "expression",
        "true",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "true"}},
    ),
    (
        "adoc_string",
        "expression",
        '"quoted"',
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": '"quoted"'}},
    ),
    (
        "adoc_binary_escaping",
        "expression",
        "a + b `+ c",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "a pass:[+] b pass:[`]pass:[+] c"}},
    ),
    (
        "adoc_unary",
        "expression",
        "!a",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "!a"}},
    ),
    (
        "adoc_parentheses",
        "expression",
        "(a + b)",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "(a pass:[+] b)"}},
    ),
    (
        "adoc_ternary",
        "expression",
        "a == 1 ? b : c",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "a == 1 ? b : c"}},
    ),
    (
        "adoc_concatenation_replication",
        "expression",
        "{a, {3{b}}}",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "{a, {3{b}}}"}},
    ),
    (
        "adoc_bits_cast",
        "expression",
        "$bits(a)",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "$bits(a)"}},
    ),
    (
        "adoc_signed_cast",
        "expression",
        "$signed(a)",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "$signed+++(+++a)"}},
    ),
    (
        "adoc_array_builtins",
        "expression",
        "$array_includes?(values, $array_size(values))",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "$array_includes?(values, $array_size(values))"}},
    ),
    (
        "adoc_enum_reference",
        "expression",
        "Mode::Machine",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "Mode::Machine"}},
    ),
    (
        "adoc_function_call_link",
        "expression",
        "helper(a, 2)",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "%%UDB_DOC_LINK%func;helper;helper%%pass:[(]a, 2)"}},
    ),
    (
        "adoc_csr_links",
        "function_body_syntax",
        "Bits<32> a = $bits(CSR[mstatus]); Bits<1> b = CSR[mstatus].MIE; CSR[mstatus].MIE = b; CSR[mstatus].sw_write(a);",
        None,
        None,
        None,
        ["adoc"],
        {
            "adoc": {
                "ok": True,
                "value": "Bits<32> a = $bits(CSR[%%UDB_DOC_LINK%csr;mstatus;CSR[mstatus]%%]);\nBits<1> b = CSR[%%UDB_DOC_LINK%csr;mstatus;mstatus%%].%%UDB_DOC_LINK%csr_field;mstatus*MIE;MIE%%;\nCSR[%%UDB_DOC_LINK%csr;mstatus;mstatus%%].%%UDB_DOC_LINK%csr_field;mstatus*MIE;MIE%% = b;\nCSR[%%UDB_DOC_LINK%csr;mstatus;CSR[mstatus]%%].sw_write(a);",
            }
        },
    ),
    (
        "adoc_declarations_assignments",
        "function_body_syntax",
        "Bits<8> a; Bits<8> b = 1; Bits<8> values[4]; a = b; values[2] = a; values[1][3:0] = 4'hf; $pc = a;",
        None,
        None,
        None,
        ["adoc"],
        {
            "adoc": {
                "ok": True,
                "value": "Bits<8> a;\nBits<8> b = 1;\nBits<8> values;\na = b;\nvalues[2] = a;\nvalues[1][3:0] = 4'hf;\n$pc = a;",
            }
        },
    ),
    (
        "adoc_if_else",
        "function_body_syntax",
        "if (a) { b = 1; } else if (c) { b = 2; } else { b = 3; }",
        None,
        None,
        None,
        ["adoc"],
        {
            "adoc": {
                "ok": True,
                "value": "if pass:[(]a) {\n  b = 1;\n} else if pass:[(]c) {\n  b = 2;\n} else {\n  b = 3;\n}",
            }
        },
    ),
    (
        "adoc_conditional_statements",
        "function_body_syntax",
        "b = 1 if (a); return b if (c);",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": "b = 1 if ((a));\nreturn b if ((c));"}},
    ),
    (
        "adoc_for_loop",
        "function_body_syntax",
        "for (Bits<8> i = 0; i < 4; i++) { values[i] = i; }",
        None,
        None,
        None,
        ["adoc"],
        {
            "adoc": {
                "ok": True,
                "value": "for pass:[(]Bits<8> i = 0; i < 4; i++) {\n  values[i] = i;\n}",
            }
        },
    ),
    (
        "adoc_multi_return_and_assignment",
        "function_body_syntax",
        "(a, -, b) = helper(); return a, b;",
        None,
        None,
        None,
        ["adoc"],
        {
            "adoc": {
                "ok": True,
                "value": "(a, -, b) = %%UDB_DOC_LINK%func;helper;helper%%pass:[()];\nreturn a, b;",
            }
        },
    ),
    (
        "adoc_empty_body",
        "function_body_syntax",
        "",
        None,
        None,
        None,
        ["adoc"],
        {"adoc": {"ok": True, "value": ""}},
    ),
]


@pytest.mark.parametrize("row", ADOC_CASES, ids=[row[0] for row in ADOC_CASES])
def test_adoc(row):
    _check(row)


# (id, root, text, setup, return type, target function, passes, expected)
OPTION_ADOC_CASES = [
    (
        "option_adoc_if_else",
        "function_body_syntax",
        "if (a == 1) { return 2; } else { return 3; }",
        None,
        None,
        None,
        ["option_adoc"],
        {"option_adoc": {"ok": True, "value": '[when,"(a == 1)"]\n2\n[when,"(a != 1)"]\n3\n'}},
    ),
    (
        "option_adoc_else_if",
        "function_body_syntax",
        "if (a) { return true; } else if (b) { return false; } else { return c; }",
        None,
        None,
        None,
        ["option_adoc"],
        {
            "option_adoc": {
                "ok": True,
                "value": '[when,"a"]\ntrue\n[when,"b"]\nfalse\n[when,"else"]\nc\n',
            }
        },
    ),
    (
        "option_adoc_ternary_binary",
        "function_body_syntax",
        "return (a == 1) ? 2 : 3;",
        None,
        None,
        None,
        ["option_adoc"],
        {"option_adoc": {"ok": True, "value": '[when,"a == 1"]\n2\n\n[when,"a != 1"]\n3\n\n'}},
    ),
    (
        "option_adoc_ternary_identifier",
        "function_body_syntax",
        "return a ? 2 : 3;",
        None,
        None,
        None,
        ["option_adoc"],
        {"option_adoc": {"ok": True, "value": '[when,"a"]\n2\n\n[when,"!(a)"]\n3\n\n'}},
    ),
    (
        "option_adoc_function_call",
        "function_body_syntax",
        "helper(a);",
        None,
        None,
        None,
        ["option_adoc"],
        {"option_adoc": {"ok": True, "value": "%%UDB_DOC_LINK%func;helper;helper%%pass:[(]a)"}},
    ),
    (
        "option_adoc_undefined_legal",
        "function_body_syntax",
        "return 36893488147419103232;",
        None,
        None,
        None,
        ["option_adoc"],
        {"option_adoc": {"ok": True, "value": "UNDEFINED_LEGAL"}},
    ),
    (
        "option_adoc_undefined_legal_deterministic",
        "function_body_syntax",
        "return 73786976294838206464;",
        None,
        None,
        None,
        ["option_adoc"],
        {"option_adoc": {"ok": True, "value": "UNDEFINED_LEGAL_DETERMINISTIC"}},
    ),
    (
        "option_adoc_csr_field_types",
        "function_body_syntax",
        "if (a) { return CsrFieldType::ROH; } else if (b) { return CsrFieldType::RWRH; } else { return CsrFieldType::RW; }",
        None,
        None,
        None,
        ["option_adoc"],
        {
            "option_adoc": {
                "ok": True,
                "value": '[when,"a"]\nRO-H\n[when,"b"]\nRW-RH\n[when,"else"]\nRW\n',
            }
        },
    ),
    (
        "option_adoc_array_element",
        "function_body_syntax",
        "return ($array_size(MTVEC_MODES) == 1) ? MTVEC_MODES[0] : UNDEFINED_LEGAL;",
        None,
        None,
        None,
        ["option_adoc"],
        {
            "option_adoc": {
                "ok": True,
                "value": '[when,"$array_size(MTVEC_MODES) == 1"]\nMTVEC_MODES[0]\n\n[when,"$array_size(MTVEC_MODES) != 1"]\nUNDEFINED_LEGAL\n\n',
            }
        },
    ),
]


@pytest.mark.parametrize("row", OPTION_ADOC_CASES, ids=[row[0] for row in OPTION_ADOC_CASES])
def test_option_adoc(row):
    _check(row)
