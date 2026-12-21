# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Human reports and structured fixed-bit instruction queries."""

__lazy_modules__ = [
    "riscv_udb.cli.reports.formatting",
    "riscv_udb.cli.reports.matching",
    "riscv_udb.cli.reports.reports",
]

from riscv_udb.cli.reports.formatting import ReportError
from riscv_udb.cli.reports.matching import (
    DecodedVariable,
    DisassemblyReport,
    InstructionMatch,
    InstructionMatcher,
    InstructionSelection,
    MatchingError,
    XlenMatches,
    decode_variable,
    parse_encoding,
    possible_xlens,
)
from riscv_udb.cli.reports.reports import (
    CsrFieldRow,
    CsrReport,
    ExtensionReport,
    ParameterListReport,
    ParameterReport,
    ParameterRow,
    ReportBuilder,
    catalog_names,
    render_csr,
    render_extension,
    render_names,
    render_parameter,
)

__all__ = [
    "CsrFieldRow",
    "CsrReport",
    "DecodedVariable",
    "DisassemblyReport",
    "ExtensionReport",
    "InstructionMatch",
    "InstructionMatcher",
    "InstructionSelection",
    "MatchingError",
    "ParameterListReport",
    "ParameterReport",
    "ParameterRow",
    "ReportBuilder",
    "ReportError",
    "XlenMatches",
    "catalog_names",
    "decode_variable",
    "parse_encoding",
    "possible_xlens",
    "render_csr",
    "render_extension",
    "render_names",
    "render_parameter",
]
