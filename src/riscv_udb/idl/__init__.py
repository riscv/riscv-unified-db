# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The IDL language (ISA Description Language): parser, syntax tree, types, and passes.

This package does not depend on the RISC-V data. ``riscv_udb.architecture.compiler`` compiles
the data's IDL code with it.

The names in ``__all__`` (the parse functions, the syntax node base class, and the
errors) are the stable public API. The node classes in :mod:`riscv_udb.idl.ast`, the symbol
table, the type system, and the passes are internal and can change.
"""

from __future__ import annotations

__lazy_modules__ = [
    "riscv_udb.idl.ast",
    "riscv_udb.idl.errors",
    "riscv_udb.idl.parser",
    "riscv_udb.idl.source",
]

from riscv_udb.idl.ast import Node
from riscv_udb.idl.errors import (
    IdlError,
    IdlInternalError,
    IdlSemanticError,
    IdlSyntaxError,
    IdlTypeError,
    IdlValueUnknown,
)
from riscv_udb.idl.parser import (
    parse,
    parse_constraint_body,
    parse_expression,
    parse_for_loop,
    parse_function_body,
    parse_instruction_operation,
    parse_isa,
)
from riscv_udb.idl.source import IdlSource

__all__ = [
    "IdlError",
    "IdlInternalError",
    "IdlSemanticError",
    "IdlSource",
    "IdlSyntaxError",
    "IdlTypeError",
    "IdlValueUnknown",
    "Node",
    "parse",
    "parse_constraint_body",
    "parse_expression",
    "parse_for_loop",
    "parse_function_body",
    "parse_instruction_operation",
    "parse_isa",
]
