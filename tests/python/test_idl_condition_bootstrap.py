# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Tests for IDL condition translation with the bootstrap symbol table."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from udb import Database
from udb.architecture.idl.environment import condition_symbol_table
from udb.conditions.expressions import (
    normalize,
    parse_condition,
)
from udb.idl import IdlSource
from udb.idl.conditions import compile_idl_condition

CORPUS = json.loads((Path(__file__).with_name("data") / "idl" / "conditions.json").read_text())


@pytest.fixture(scope="module")
def condition_symbols():
    return condition_symbol_table(Database.bundled().resolve())


@pytest.mark.parametrize("case", CORPUS["cases"], ids=lambda case: case["id"])
def test_bootstrap_translation_case(case, condition_symbols):
    before = condition_symbols.snapshot_values()
    condition = compile_idl_condition(
        case["text"], condition_symbols, source=IdlSource(case["text"], label=case["id"])
    )
    assert normalize(condition) == normalize(parse_condition(case["expect"]))
    assert not condition.has_unresolved
    assert condition_symbols.levels == 1
    assert condition_symbols.snapshot_values() == before
