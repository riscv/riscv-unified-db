# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""One configured RISC-V architecture.

A ``Configuration`` is a YAML declaration of the extensions and parameter values of a
design. ``Database.configure()`` combines it with the data to make a
``ConfiguredArchitecture``, which answers questions such as "is this instruction
present?". ``compiler`` compiles the architecture's IDL code for one configuration.
"""
