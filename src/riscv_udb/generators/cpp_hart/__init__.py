# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Offline C++ hart/ISS source generation; native builds remain a separate step."""

__lazy_modules__ = [
    "riscv_udb.generators.cpp_hart.generator",
    "riscv_udb.generators.cpp_hart.resources",
    "riscv_udb.generators.cpp_hart.types",
]

from riscv_udb.generators.cpp_hart.generator import (
    BUILD_TYPES,
    CONFIG_ARTIFACTS,
    SHARED_ARTIFACTS,
    CppHartGenerator,
)
from riscv_udb.generators.cpp_hart.resources import RuntimeResources
from riscv_udb.generators.cpp_hart.types import CppGenerationError

__all__ = [
    "BUILD_TYPES",
    "CONFIG_ARTIFACTS",
    "SHARED_ARTIFACTS",
    "CppGenerationError",
    "CppHartGenerator",
    "RuntimeResources",
]
