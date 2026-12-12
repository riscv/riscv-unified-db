# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Shared whole-tree traversal helpers."""

from __future__ import annotations

from collections.abc import Iterator

from riscv_udb.idl.ast import Node


def walk(node: Node) -> Iterator[Node]:
    """Yield *node* and every descendant in source order."""

    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))
