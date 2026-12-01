# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Tests for IDL condition translation with the bootstrap symbol table."""

from __future__ import annotations

import pytest

from udb import Database
from udb.architecture.compiler.environment import condition_symbol_table
from udb.conditions.expressions import (
    normalize,
    parse_condition,
)
from udb.idl import IdlSource
from udb.idl.conditions import compile_idl_condition


def _param(name, **test):
    return {"param": {"name": name, **test}}


def _implies(condition, then):
    return {"if": condition, "then": then}


MXLEN_32 = _param("MXLEN", equal=32)


@pytest.fixture(scope="module")
def condition_symbols():
    return condition_symbol_table(Database.bundled())


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "MXLEN == 32 -> ASID_WIDTH <= 9;",
            _implies(MXLEN_32, _param("ASID_WIDTH", lessThanOrEqual=9)),
        ),
        (
            "implemented?(ExtensionName::Sstc) -> STI_INTR_IMPL;",
            _implies({"extension": {"name": "Sstc"}}, _param("STI_INTR_IMPL", equal=True)),
        ),
        (
            "(MXLEN == 32) && !implemented?(ExtensionName::Sv32) -> (PHYS_ADDR_WIDTH <= 32);",
            _implies(
                {"allOf": [MXLEN_32, {"not": {"extension": {"name": "Sv32"}}}]},
                _param("PHYS_ADDR_WIDTH", lessThanOrEqual=32),
            ),
        ),
        (
            "-> (HPM_COUNTER_EN[3] || HPM_COUNTER_EN[4]);",
            {
                "anyOf": [
                    _param("HPM_COUNTER_EN", index=3, equal=True),
                    _param("HPM_COUNTER_EN", index=4, equal=True),
                ]
            },
        ),
        (
            '(MISALIGNED_MAX_ATOMICITY_GRANULE_SIZE > 1) -> (MISALIGNED_LDST_EXCEPTION_PRIORITY == "low");',
            _implies(
                _param("MISALIGNED_MAX_ATOMICITY_GRANULE_SIZE", greaterThan=1),
                _param("MISALIGNED_LDST_EXCEPTION_PRIORITY", equal="low"),
            ),
        ),
        (
            "($array_size(SXLEN) == 1 && SXLEN[0] == 32) -> STVAL_WIDTH <= 32;",
            _implies(
                {
                    "allOf": [
                        _param("SXLEN", size=True, equal=1),
                        _param("SXLEN", index=0, equal=32),
                    ]
                },
                _param("STVAL_WIDTH", lessThanOrEqual=32),
            ),
        ),
        (
            "!$array_includes?(SXLEN, 64) -> !$array_includes?(VSXLEN, 64);",
            _implies({"not": _param("SXLEN", includes=64)}, {"not": _param("VSXLEN", includes=64)}),
        ),
        (
            "(MXLEN == 32) -> (CONFIG_PTR_ADDRESS[2:0] == 0);",
            _implies(MXLEN_32, _param("CONFIG_PTR_ADDRESS", range="2-0", equal=0)),
        ),
        (
            "# A comment.\n!GSTAGE_MODE_BARE -> SV32X4_TRANSLATION;",
            _implies(
                {"not": _param("GSTAGE_MODE_BARE", equal=True)},
                _param("SV32X4_TRANSLATION", equal=True),
            ),
        ),
        (
            "MXLEN == 32 -> ASID_WIDTH <= 9;\nMXLEN == 32 -> VMID_WIDTH <= 7;",
            {
                "allOf": [
                    _implies(MXLEN_32, _param("ASID_WIDTH", lessThanOrEqual=9)),
                    _implies(MXLEN_32, _param("VMID_WIDTH", lessThanOrEqual=7)),
                ]
            },
        ),
        (
            (
                "-> implemented?(ExtensionName::H);\n"
                "for (U32 i = 3; i < 5; i++) { HPM_COUNTER_EN[i] -> HCOUNTENABLE_EN[i]; }"
            ),
            {
                "allOf": [
                    {"extension": {"name": "H"}},
                    {
                        "allOf": [
                            _implies(
                                _param("HPM_COUNTER_EN", index=i, equal=True),
                                _param("HCOUNTENABLE_EN", index=i, equal=True),
                            )
                            for i in (3, 4)
                        ]
                    },
                ]
            },
        ),
    ],
)
def test_translation(text, expected, condition_symbols):
    before = condition_symbols.snapshot_values()
    condition = compile_idl_condition(text, condition_symbols, source=IdlSource(text, label="case"))
    assert normalize(condition) == normalize(parse_condition(expected))
    assert not condition.has_unresolved
    assert condition_symbols.levels == 1
    assert condition_symbols.snapshot_values() == before
