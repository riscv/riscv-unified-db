# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Read the RISC-V data.

The ``Database`` reads the YAML files, applies overlays, expands ``$inherits``, and gives
typed records (extensions, instructions, CSRs, parameters, ...). This package also has the
JSON Schema validation and the YAML writer for resolved data. It knows nothing about
configurations.
"""
