SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
SPDX-License-Identifier: BSD-3-Clause-Clear

legacy-unit.txt is a frozen expectation for a hand-written mock input. It does
not use the repository data.

native-{all,rv32,rv64,full}-stdout.txt and legacy-all-file.txt are reviewed
goldens for the complete real-data table with _, rv32, rv64 and
cfgs/mc100-32-full-example.yaml. After a data change, run:

    uv run pytest --update-goldens tests/python/test_instruction_table_bundled.py

Review the diff before you commit it. All files are compared verbatim.
