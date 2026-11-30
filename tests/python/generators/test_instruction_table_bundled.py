# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The complete table of the real data, compared with a reviewed golden.

Run ``pytest --update-goldens`` to rewrite the golden after a data change.
"""

from pathlib import Path

from udb import Database
from udb.generators.instruction_table import generate_instruction_table

FIXTURES = Path(__file__).parent / "data/instruction_table"
ROOT = Path(__file__).parents[3]


def test_bundled_table_matches_golden(golden):
    golden(FIXTURES / "table.txt", generate_instruction_table(Database.bundled()))


def test_source_tree_table_matches_bundled():
    source = Database.from_path(ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas")
    actual = generate_instruction_table(source)
    assert actual.encode() == (FIXTURES / "table.txt").read_bytes()
