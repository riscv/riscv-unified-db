# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import json
from pathlib import Path

import pytest
from idl_semantics_helpers import assert_case_matches, compile_func_body, compile_isa, make_symtab

from udb.idl import IdlTypeError

DATA_FILE = Path(__file__).parent / "data" / "idl" / "statements.json"
CASES = json.loads(DATA_FILE.read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_statement_case(case):
    assert_case_matches(case)


def test_post_decrement_assignment_rhs_is_rejected():
    with pytest.raises(
        IdlTypeError, match="Post-decrement is not a valid assignment right-hand side"
    ):
        compile_func_body("Bits<8> i = 3; Bits<8> a = 0; a = i--;", make_symtab())


def test_wrong_function_argument_type_has_diagnostic():
    text = (
        "%version: 1.0\n"
        "function f { arguments Boolean a description { f } body { } }\n"
        "function c { description { c } body { f(1); } }\n"
    )
    with pytest.raises(IdlTypeError, match="Wrong type for argument number 1"):
        compile_isa(text, make_symtab())
