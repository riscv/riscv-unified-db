# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Deep copies of YAML-like data.

Shared data is read-only. A plain copy is for code that needs real dicts and lists, for example
JSON and YAML writers and jsonschema.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from riscv_udb.errors import DataError

_CONTAINERS = (Mapping, list, tuple, set, frozenset)


def read_only_copy(value: Any) -> Any:
    """Return a deep copy that cannot be changed: mappings are read-only and sequences are tuples."""
    return _copy(value, set(), read_only=True)


def plain_copy(value: Any) -> Any:
    """Return a deep copy made of plain dicts and lists."""
    return _copy(value, set(), read_only=False)


def _copy(value: Any, active: set[int], *, read_only: bool) -> Any:
    if not isinstance(value, _CONTAINERS):
        return value
    if id(value) in active:
        raise DataError("Recursive YAML aliases are not supported")
    active.add(id(value))
    try:
        if isinstance(value, Mapping):
            copied = {key: _copy(item, active, read_only=read_only) for key, item in value.items()}
            return MappingProxyType(copied) if read_only else copied
        items = [_copy(item, active, read_only=read_only) for item in value]
        if not read_only:
            return items
        return frozenset(items) if isinstance(value, set | frozenset) else tuple(items)
    finally:
        active.remove(id(value))
