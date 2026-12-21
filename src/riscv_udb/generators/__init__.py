# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Write files from the data: headers, encodings, documents, and the C++ hart.

Each ``riscv-udb generate <command>`` has one function here, ``generate_<command>``, with the
same options. A function that makes one file returns its text. A function that makes a
directory writes it and returns the relative paths that changed. With ``check=True``, it
writes nothing and returns the paths that are different.

The names in ``__all__`` are public. The submodules are internal.
"""

__lazy_modules__ = [
    "riscv_udb.generators.config_headers",
    "riscv_udb.generators.cpp_hart.generator",
    "riscv_udb.generators.encodings",
    "riscv_udb.generators.extension_docs.documents",
    "riscv_udb.generators.instruction_table",
    "riscv_udb.generators.profile_configs",
    "riscv_udb.generators.schemas.bundle",
    "riscv_udb.generators.schemas.docs",
]

from riscv_udb.generators.config_headers import generate_config_header
from riscv_udb.generators.cpp_hart.generator import generate_cpp_hart
from riscv_udb.generators.encodings import generate_encoding
from riscv_udb.generators.extension_docs.documents import generate_extension_document
from riscv_udb.generators.instruction_table import generate_instruction_table
from riscv_udb.generators.profile_configs import generate_profile_configs
from riscv_udb.generators.schemas.bundle import generate_schema_bundle
from riscv_udb.generators.schemas.docs import generate_schema_docs

__all__ = [
    "generate_config_header",
    "generate_cpp_hart",
    "generate_encoding",
    "generate_extension_document",
    "generate_instruction_table",
    "generate_profile_configs",
    "generate_schema_bundle",
    "generate_schema_docs",
]
