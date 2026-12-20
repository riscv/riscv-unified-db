# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Translation-only signatures and genuine configuration-independent globals."""

from __future__ import annotations

from typing import TYPE_CHECKING

from riscv_udb.architecture.compiler.globals import global_definition
from riscv_udb.idl.parser import parse_isa
from riscv_udb.idl.source import IdlSource
from riscv_udb.idl.symbols import SymbolTable

if TYPE_CHECKING:
    from riscv_udb.database.database import Database

_PREDICATE_SIGNATURES = """%version: 1.0
generated function implemented? {
  returns Boolean
  arguments ExtensionName extension
  description { Configuration-dependent extension presence. }
}
generated function implemented_version? {
  returns Boolean
  arguments ExtensionName extension, String version_requirement
  description { Configuration-dependent extension version presence. }
}
generated function implemented_csr? {
  returns Boolean
  arguments Bits<12> csr_addr
  description { Configuration-dependent CSR address presence. }
}
builtin function xlen {
  returns Bits<8>
  description { Effective XLEN, symbolic until an execution scope is supplied. }
}
"""


def add_predicate_signatures(symtab: SymbolTable) -> None:
    """Register generated predicates and xlen's native signature, never its stateful body."""
    source = IdlSource(text=_PREDICATE_SIGNATURES, label="<condition-predicate-signatures>")
    for function in parse_isa(source.text, source=source).functions:
        function.add_symbol(symtab)


def add_encoding_size_constant(database: Database, symtab: SymbolTable) -> None:
    """Register only the translation constant from genuine captured globals."""
    definition = global_definition(database, "INSTR_ENC_SIZE")
    if definition is not None:
        definition.type_check(symtab)
