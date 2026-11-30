# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Extension document source generation."""

from udb.generators.extension_docs.documents import (
    generate_extension_document,
    render_extension_document,
)
from udb.generators.extension_docs.model import (
    DocumentOptions,
    ExtensionDocumentError,
    ProseProvider,
    select_extensions,
)
from udb.generators.extension_docs.pdf import PdfOptions, PdfRenderError, render_extension_pdf
from udb.generators.extension_docs.xqci import xqci_selectors

__all__ = [
    "DocumentOptions",
    "ExtensionDocumentError",
    "PdfOptions",
    "PdfRenderError",
    "ProseProvider",
    "generate_extension_document",
    "render_extension_document",
    "render_extension_pdf",
    "select_extensions",
    "xqci_selectors",
]
