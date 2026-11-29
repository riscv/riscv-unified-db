# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import json
from pathlib import Path

import pytest
from idl_passes_helpers import assert_case_matches

DATA_FILE = Path(__file__).parent / "data" / "idl" / "passes.json"
ALL_CASES = json.loads(DATA_FILE.read_text(encoding="utf-8"))["cases"]
FUNCTION_CASES = [
    case
    for case in ALL_CASES
    if any(name.startswith("reachable_functions") for name in case["passes"])
]
EXCEPTION_CASES = [case for case in ALL_CASES if "reachable_exceptions" in case["passes"]]


@pytest.mark.parametrize("case", FUNCTION_CASES, ids=[case["id"] for case in FUNCTION_CASES])
def test_reachable_functions_case(case):
    assert_case_matches(case)


@pytest.mark.parametrize("case", EXCEPTION_CASES, ids=[case["id"] for case in EXCEPTION_CASES])
def test_reachable_exceptions_case(case):
    assert_case_matches(case)
