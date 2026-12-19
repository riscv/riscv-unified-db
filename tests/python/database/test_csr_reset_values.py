# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

from pathlib import Path

from riscv_udb.database.database import SourceDatabase

REPO_ROOT = Path(__file__).parents[3]


def test_generic_csr_fields_with_unspecified_reset_state_are_undefined_legal() -> None:
    # The privileged spec leaves this state unspecified at reset (norm:rst_other_state_unspec),
    # so the generic architecture spec must not hardcode a concrete reset value.
    database = SourceDatabase.from_path(REPO_ROOT / "spec" / "std" / "isa")
    expected = [
        ("mepc", "PC"),
        ("mtvec", "BASE"),
        ("mtval", "VALUE"),
        ("mscratch", "SCRATCH"),
        ("mstatus", "GVA"),
        ("mstatush", "GVA"),
        ("instret", "COUNT"),
    ]
    for csr_name, field_name in expected:
        reset_value = database.csr(csr_name)["fields"][field_name]["reset_value"]
        assert reset_value == "UNDEFINED_LEGAL", (
            f"{csr_name}.{field_name}: expected reset_value UNDEFINED_LEGAL, got reset_value={reset_value!r}"
        )
