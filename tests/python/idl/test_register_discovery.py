# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import pytest

from riscv_udb.idl.ast import AryElementAssignment, FunctionCallExpression
from riscv_udb.idl.passes._walk import walk

from .passes_helpers import destination_registers, prune, run_synthetic_case, source_registers

FIELDS = ("id", "root", "text", "setup", "return_type", "target", "passes", "expected")


def _check(row):
    case = dict(zip(FIELDS, row, strict=True))
    assert run_synthetic_case(case)["passes"] == case["expected"]


# (id, root, text, setup, return type, target function, passes, expected)
REGISTERS_CASES = [
    (
        "source_register_f_known_index",
        "expression",
        "F[rs1]",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        None,
        None,
        ["source_registers"],
        {"source_registers": {"ok": True, "value": [{"file": "F", "index": 3}]}},
    ),
    (
        "destination_register_f_known_index",
        "function_body",
        "F[rd] = v;",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        "void",
        None,
        ["destination_registers"],
        {"destination_registers": {"ok": True, "value": [{"file": "F", "index": 7}]}},
    ),
    (
        "source_register_x_known_index",
        "expression",
        "X[rs2]",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        None,
        None,
        ["source_registers"],
        {"source_registers": {"ok": True, "value": [{"file": "X", "index": 4}]}},
    ),
    (
        "register_reads_are_unique",
        "function_body",
        "Bits<64> a = F[rs1]; Bits<64> b = F[rs1]; Bits<64> c = X[rs2];",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        "void",
        None,
        ["source_registers"],
        {
            "source_registers": {
                "ok": True,
                "value": [{"file": "F", "index": 3}, {"file": "X", "index": 4}],
            }
        },
    ),
    (
        "destination_register_nested_bit_write",
        "function_body",
        "F[rd][3] = 1;",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        "void",
        None,
        ["destination_registers"],
        {"destination_registers": {"ok": True, "value": [{"file": "F", "index": 7}]}},
    ),
    (
        "destination_register_nested_range_write",
        "function_body",
        "F[rd][7:0] = 8'hff;",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        "void",
        None,
        ["destination_registers"],
        {"destination_registers": {"ok": True, "value": [{"file": "F", "index": 7}]}},
    ),
    (
        "source_register_unknown_index",
        "expression",
        "F[unknown_idx]",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        None,
        None,
        ["source_registers"],
        {
            "source_registers": {
                "error": "Idl::ComplexRegDetermination",
                "error_class": "Idl::ComplexRegDetermination",
                "ok": False,
            }
        },
    ),
    (
        "destination_register_unknown_index",
        "function_body",
        "F[unknown_idx] = v;",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        "void",
        None,
        ["destination_registers"],
        {
            "destination_registers": {
                "error": "Idl::ComplexRegDetermination",
                "error_class": "Idl::ComplexRegDetermination",
                "ok": False,
            }
        },
    ),
    (
        "local_array_is_not_register_file",
        "function_body",
        "Bits<64> values[4]; Bits<64> a = values[1]; values[2] = a;",
        {
            "mxlen": 64,
            "possible_xlens": [64],
            "register_files": [
                {"count": 32, "name": "X", "width": "MXLEN"},
                {"count": 32, "name": "F", "width": 64},
            ],
            "vars": [
                {"name": "rs1", "type": "Bits<5>", "value": 3},
                {"name": "rs2", "type": "Bits<5>", "value": 4},
                {"name": "rd", "type": "Bits<5>", "value": 7},
                {"name": "unknown_idx", "type": "Bits<5>"},
                {"name": "v", "type": "Bits<64>"},
            ],
        },
        "void",
        None,
        ["source_registers", "destination_registers"],
        {
            "destination_registers": {"ok": True, "value": []},
            "source_registers": {"ok": True, "value": []},
        },
    ),
]


@pytest.mark.parametrize("row", REGISTERS_CASES, ids=[row[0] for row in REGISTERS_CASES])
def test_registers(row):
    _check(row)


# (id, root, text, setup, return type, target function, passes, expected)
REFERENCED_CSRS_CASES = [
    (
        "referenced_csr_read",
        "expression",
        "CSR[mockcsr]",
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
            "vars": [{"name": "value", "type": "Bits<32>"}],
        },
        None,
        None,
        ["referenced_csrs"],
        {"referenced_csrs": {"ok": True, "value": ["mockcsr"]}},
    ),
    (
        "referenced_csr_field_read",
        "expression",
        "CSR[mockcsr].ONE",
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
            "vars": [{"name": "value", "type": "Bits<32>"}],
        },
        None,
        None,
        ["referenced_csrs"],
        {"referenced_csrs": {"ok": True, "value": ["mockcsr"]}},
    ),
    (
        "referenced_csr_field_write",
        "function_body",
        "CSR[mockcsr].UNKNOWN = value;",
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
            "vars": [{"name": "value", "type": "Bits<32>"}],
        },
        "void",
        None,
        ["referenced_csrs"],
        {"referenced_csrs": {"ok": True, "value": ["mockcsr"]}},
    ),
    (
        "referenced_csr_software_write",
        "function_body",
        "CSR[mockcsr].sw_write(value);",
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
            "vars": [{"name": "value", "type": "Bits<32>"}],
        },
        "void",
        None,
        ["referenced_csrs"],
        {"referenced_csrs": {"ok": True, "value": ["mockcsr"]}},
    ),
    (
        "referenced_csrs_unique_sorted",
        "function_body",
        "Bits<32> a = $bits(CSR[testcsr]); Bits<32> b = $bits(CSR[mockcsr]); Bits<32> c = $bits(CSR[testcsr]);",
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
            "vars": [{"name": "value", "type": "Bits<32>"}],
        },
        "void",
        None,
        ["referenced_csrs"],
        {"referenced_csrs": {"ok": True, "value": ["mockcsr", "testcsr"]}},
    ),
    (
        "no_referenced_csrs",
        "function_body",
        "Bits<32> a = value + 1;",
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
            "vars": [{"name": "value", "type": "Bits<32>"}],
        },
        "void",
        None,
        ["referenced_csrs"],
        {"referenced_csrs": {"ok": True, "value": []}},
    ),
]


@pytest.mark.parametrize(
    "row", REFERENCED_CSRS_CASES, ids=[row[0] for row in REFERENCED_CSRS_CASES]
)
def test_referenced_csrs(row):
    _check(row)


@pytest.mark.parametrize(
    ("instruction", "operand", "discover"),
    [
        ("ld", "xd", destination_registers),
        ("sd", "xs2", source_registers),
        ("c.sdsp", "xs2", source_registers),
    ],
)
def test_rv32_register_pair_at_x0_does_not_touch_x1(configured, instruction, operand, discover):
    operation = configured("rv32").instruction_operation(instruction, effective_xlen=32)

    def touched(register):
        operation.symtab.get(operand).value = register
        body = prune(operation.ast, operation.symtab)
        return {ref.index for ref in discover(body, operation.symtab)}

    assert {12, 13} <= touched(12)
    assert 1 not in touched(0)


def test_rv32_ld_reads_both_words_before_it_writes_a_register(configured):
    # A trap on the second word must leave the base register intact when it is also xd.
    operation = configured("rv32").instruction_operation("ld", effective_xlen=32)
    nodes = list(walk(prune(operation.ast, operation.symtab)))
    reads = [
        n.start for n in nodes if isinstance(n, FunctionCallExpression) and n.name == "read_memory"
    ]
    writes = [n.start for n in nodes if isinstance(n, AryElementAssignment)]
    assert reads and writes
    assert max(reads) < min(writes)
