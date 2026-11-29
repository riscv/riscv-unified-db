# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Shared extension-document test helpers."""

from __future__ import annotations

from udb.generators.extension_docs.prose import (
    configured_prose_provider as _configured_prose_provider,
)


def configured_prose_provider(architecture):
    """Bind tests to the installed production prose adapter."""
    return _configured_prose_provider(architecture)
