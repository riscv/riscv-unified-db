# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The ``riscv-udb`` command. Each command group has one module."""

__lazy_modules__ = [
    "riscv_udb.cli.root",
]

from riscv_udb.cli.root import app, main

__all__ = ["app", "main"]
