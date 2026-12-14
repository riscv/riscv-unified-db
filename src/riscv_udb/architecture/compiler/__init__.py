# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Compile the IDL code of a configured architecture.

The IDL language itself (parser, types, passes) is in ``riscv_udb.idl`` and does not depend on
the data. This package connects the two: it collects the IDL of the instructions, CSRs, and
global functions, gives it the parameter values of a configuration, and type-checks it.
"""
