# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The ``udb`` command. Each command group has one module."""

from udb.cli.root import app, main

__all__ = ["app", "main"]
