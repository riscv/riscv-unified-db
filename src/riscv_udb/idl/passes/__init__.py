# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Whole-tree IDL semantic and rendering passes.

Semantic state is explicit. Pruning owns its tree and symbol values; reachability
caches are caller-owned and hold complete specialized transitive closures.
``constexpr``, ``control_flow``, and ``written`` replace the hart generator's
AST monkey patches. Decoder records describe one effective XLEN and accept
consumer-supplied C++ names and implementation guards.

AsciiDoc functions emit source only, entirely in Python. Rendering is an
external consumer step using an already installed Asciidoctor/official PDF
renderer; no renderer is bundled here.
"""

__lazy_modules__ = [
    "riscv_udb.idl.passes.adoc",
    "riscv_udb.idl.passes.decode_tree",
    "riscv_udb.idl.passes.discovery",
    "riscv_udb.idl.passes.hart",
    "riscv_udb.idl.passes.pruning",
    "riscv_udb.idl.passes.reachability",
    "riscv_udb.idl.passes.returns",
]

from riscv_udb.idl.passes.adoc import to_adoc, to_option_adoc
from riscv_udb.idl.passes.decode_tree import (
    DecodeEncoding,
    DecodeGenerator,
    DecodeNodeKind,
    DecodeTreeNode,
    DecodeVariable,
    build_decode_tree,
    decode_variable_allowed_condition,
    extract_decode_variable,
)
from riscv_udb.idl.passes.discovery import (
    RegisterRef,
    destination_registers,
    referenced_csrs,
    source_registers,
)
from riscv_udb.idl.passes.hart import constexpr, control_flow, written
from riscv_udb.idl.passes.pruning import prune
from riscv_udb.idl.passes.reachability import reachable_exceptions, reachable_functions
from riscv_udb.idl.passes.returns import ConditionalReturnValue, return_values

__all__ = [
    "ConditionalReturnValue",
    "DecodeEncoding",
    "DecodeGenerator",
    "DecodeNodeKind",
    "DecodeTreeNode",
    "DecodeVariable",
    "RegisterRef",
    "build_decode_tree",
    "constexpr",
    "control_flow",
    "decode_variable_allowed_condition",
    "destination_registers",
    "extract_decode_variable",
    "prune",
    "reachable_exceptions",
    "reachable_functions",
    "referenced_csrs",
    "return_values",
    "source_registers",
    "to_adoc",
    "to_option_adoc",
    "written",
]
