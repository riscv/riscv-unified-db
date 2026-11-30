# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Instruction-encoding sources for C, SystemVerilog, and Go."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from udb.generators.encodings.c import generate_c_encoding
from udb.generators.encodings.go import generate_go
from udb.generators.encodings.inputs import GO_EXTENSIONS, EncodingGeneratorError, ExceptionRecord
from udb.generators.encodings.systemverilog import generate_sv_decode

type EncodingFormat = Literal["c-encoding", "sv-decode", "go-encoding"]


def _exception_records(path: Path) -> tuple[ExceptionRecord, ...]:
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise EncodingGeneratorError(f"{path}: cannot read exception records: {error}") from error
    if not isinstance(rows, list):
        raise EncodingGeneratorError(f"{path}: exception records must be a JSON array")
    return tuple(ExceptionRecord.from_mapping(row) for row in rows)


def render_encoding(
    architecture,
    format_: EncodingFormat,
    *,
    arch: str | None = None,
    extensions: Sequence[str] | None = None,
    include_all: bool = False,
    exception_records: Path | None = None,
    package_name: str = "riscv_decode_package",
) -> str:
    """Render one encoding source as text.

    ``arch`` is ``RV32``, ``RV64``, or ``BOTH``. The default is ``RV64`` for Go and
    ``BOTH`` for the others. Without ``extensions``, C and SystemVerilog include all
    instructions, and Go uses its standard extension list.
    """
    is_go = format_ == "go-encoding"
    options: dict[str, object] = {
        "arch": arch or ("RV64" if is_go else "BOTH"),
        "extensions": GO_EXTENSIONS if is_go and extensions is None else tuple(extensions or ()),
        "include_all": include_all or (not is_go and extensions is None),
    }
    if is_go:
        return generate_go(architecture, **options)
    if exception_records is not None:
        options["exception_records"] = _exception_records(exception_records)
    if format_ == "c-encoding":
        return generate_c_encoding(architecture, **options)
    return generate_sv_decode(architecture, package_name=package_name, **options)
