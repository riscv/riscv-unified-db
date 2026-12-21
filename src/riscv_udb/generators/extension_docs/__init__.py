# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Extension document source generation."""

__lazy_modules__ = [
    "riscv_udb.generators.extension_docs.documents",
    "riscv_udb.generators.extension_docs.model",
    "riscv_udb.generators.extension_docs.pdf",
    "riscv_udb.generators.extension_docs.xqci",
]

from riscv_udb.generators.extension_docs.documents import (
    generate_extension_document,
    render_extension_document,
)
from riscv_udb.generators.extension_docs.model import (
    DocumentOptions,
    ExtensionDocumentError,
    select_extensions,
)
from riscv_udb.generators.extension_docs.pdf import (
    PdfRenderError,
    PdfToolError,
    render_extension_pdf,
)
from riscv_udb.generators.extension_docs.xqci import xqci_selectors

__all__ = [
    "DocumentOptions",
    "ExtensionDocumentError",
    "PdfRenderError",
    "PdfToolError",
    "generate_extension_document",
    "render_extension_document",
    "render_extension_pdf",
    "select_extensions",
    "xqci_selectors",
]
