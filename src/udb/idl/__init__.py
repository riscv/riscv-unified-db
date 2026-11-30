# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The IDL language (ISA Description Language): parser, syntax tree, types, and passes.

This package does not depend on the RISC-V data. ``udb.architecture.compiler`` compiles
the data's IDL code with it.

The names in ``__all__`` (the parse functions, the syntax node base class, and the
errors) are the stable public API. The node classes in :mod:`udb.idl.ast`, the symbol
table, the type system, and the passes are internal and can change.
"""

from __future__ import annotations

from udb.idl.ast import Node
from udb.idl.errors import (
    IdlError,
    IdlInternalError,
    IdlSemanticError,
    IdlSyntaxError,
    IdlTypeError,
    IdlValueUnknown,
)
from udb.idl.parser import (
    parse,
    parse_constraint_body,
    parse_expression,
    parse_for_loop,
    parse_function_body,
    parse_instruction_operation,
    parse_isa,
)
from udb.idl.source import IdlSource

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
