# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Immutable copies of YAML-like data, and mutable copies back."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from udb.errors import DataError


def freeze(value: Any, _active: set[int] | None = None) -> Any:
    """Return an immutable copy: mappings become read-only and sequences become tuples."""
    if not isinstance(value, Mapping | list | tuple | set | frozenset):
        return value
    active = set() if _active is None else _active
    identity = id(value)
    if identity in active:
        raise DataError("Recursive YAML aliases are not supported")
    active.add(identity)
    try:
        if isinstance(value, Mapping):
            return MappingProxyType({key: freeze(item, active) for key, item in value.items()})
        if isinstance(value, set | frozenset):
            return frozenset(freeze(item, active) for item in value)
        return tuple(freeze(item, active) for item in value)
    finally:
        active.remove(identity)


def thaw(value: Any) -> Any:
    """Return a mutable copy of frozen data: dicts and lists."""
    if isinstance(value, Mapping):
        return {key: thaw(item) for key, item in value.items()}
    if isinstance(value, tuple | list | frozenset):
        return [thaw(item) for item in value]
    return value
