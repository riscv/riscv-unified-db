# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Find the tracked layout outputs, so that tests do not hard-code their number."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

ROOT = Path(__file__).parents[3]
STANDARD_ROOT = PurePosixPath("spec/std/isa")
QC_ROOT = PurePosixPath("spec/custom/isa/qc_iu")
_MARKER = "# WARNING: This file is auto-generated from "


def generated_files(root: PurePosixPath) -> frozenset[PurePosixPath]:
    """Tracked YAML files below ``root`` whose header names a ``.layout`` template."""
    return frozenset(
        PurePosixPath(path.relative_to(ROOT).as_posix())
        for path in (ROOT / root).rglob("*.yaml")
        if _MARKER in path.read_text(encoding="utf-8")[:1000]
    )


def layout_templates(root: PurePosixPath) -> frozenset[PurePosixPath]:
    return frozenset(
        PurePosixPath(path.relative_to(ROOT).as_posix()) for path in (ROOT / root).rglob("*.layout")
    )
