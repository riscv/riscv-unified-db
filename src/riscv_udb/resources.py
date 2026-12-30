# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Locate UDB data in a source checkout or an installed wheel."""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Any

from riscv_udb.errors import DataError

_CHECKOUT = Path(__file__).resolve().parents[2]


def _bundled_data_root() -> Any:
    return resources.files("riscv_udb").joinpath("_data")


def is_wheel_install() -> bool:
    """Return whether the package runs from a wheel with bundled data, not a source checkout."""

    return _bundled_data_root().is_dir()


def package_data_root() -> Any:
    """Return the root that holds repository-relative data such as ``spec/std/isa``.

    A wheel holds a copy of the data in ``riscv_udb/_data``. A source checkout, including an
    editable install, uses the repository files directly.
    """

    bundled = _bundled_data_root()
    if bundled.is_dir():
        return bundled
    if (_CHECKOUT / "pyproject.toml").is_file() and (_CHECKOUT / "spec/std/isa").is_dir():
        return _CHECKOUT
    raise DataError("The riscv-udb data could not be located")
