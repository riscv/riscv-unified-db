# Copyright (c) Charlie Jenkins
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The instruction table of the real data.

The golden has the header and a few rows that show each row format. Run
``pytest --update-goldens`` to rewrite it, then review the diff.
"""

from functools import cache
from pathlib import Path

from riscv_udb import Database
from riscv_udb.generators.instruction_table import generate_instruction_table

FIXTURES = Path(__file__).parent / "data/instruction_table"
ROOT = Path(__file__).parents[3]
# Rows with sign extension (~), left shift (<), invalid values (!), split fields, compressed
# encodings, and separate RV32 and RV64 encodings.
SAMPLE = (
    "add",
    "addi",
    "addw",
    "amocas.d",
    "amocas.q",
    "beq",
    "c.addi",
    "c.addi4spn",
    "c.lwsp",
    "ld",
    "lr.w",
    "vadd.vv",
)
BASES = {"common", "32", "64", "common,32", "common,64"}


@cache
def table() -> str:
    return generate_instruction_table(Database.bundled())


def rows() -> list[list[str]]:
    return [line.split() for line in table().splitlines() if line and not line.startswith("#")]


def test_header_and_sample_rows_match_golden(golden):
    header = [line for line in table().splitlines() if line.startswith("#")]
    sample = [" ".join(row) for row in rows() if row[0] in SAMPLE]
    golden(FIXTURES / "table.txt", "\n".join(header + sample) + "\n")


def test_every_instruction_has_sorted_rows_with_known_bases():
    database = Database.bundled()
    names = [row[0] for row in rows()]
    assert names == sorted(names)
    assert set(names) == {instruction.name for instruction in database.instructions}
    for row in rows():
        assert row[1] in BASES, row
        assert row[2], row


def test_source_tree_table_matches_bundled():
    source = Database.from_path(ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas")
    assert generate_instruction_table(source) == table()
