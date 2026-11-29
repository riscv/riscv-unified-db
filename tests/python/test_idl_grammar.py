# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Data-driven grammar tests for the IDL parser.

Each case in ``tests/python/data/idl/grammar_edges.json`` has the expected syntax tree, or the
expected position of the syntax error.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from udb.idl import IdlSyntaxError, parser

DATA_FILE = Path(__file__).parent / "data" / "idl" / "grammar_edges.json"


def _load_cases() -> list[dict[str, Any]]:
    doc = json.loads(DATA_FILE.read_text())
    cases = doc["cases"]
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "duplicate case ids in grammar_edges.json"
    return cases


CASES = _load_cases()
ACCEPTED_CASES = [c for c in CASES if c["expect"]["ok"]]
REJECTED_CASES = [c for c in CASES if not c["expect"]["ok"]]
ROUND_TRIP_CASES = [c for c in ACCEPTED_CASES if c["expect"].get("round_trip")]


def _normalize_source_file(node: Any) -> Any:
    """Replace each source "file" label: the label is chosen by the caller, not the grammar."""
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if key == "source" and isinstance(value, dict) and "file" in value:
                out[key] = {**value, "file": "<normalized>"}
            else:
                out[key] = _normalize_source_file(value)
        return out
    if isinstance(node, list):
        return [_normalize_source_file(v) for v in node]
    return node


def _strip_source(node: Any) -> Any:
    """Remove all "source" keys recursively, for round-trip comparisons modulo spans."""
    if isinstance(node, dict):
        return {k: _strip_source(v) for k, v in node.items() if k != "source"}
    if isinstance(node, list):
        return [_strip_source(v) for v in node]
    return node


@pytest.mark.parametrize("case", ACCEPTED_CASES, ids=[c["id"] for c in ACCEPTED_CASES])
def test_accepted_case_has_expected_tree(case: dict[str, Any]) -> None:
    node = parser.parse(case["text"], root=case["root"])
    assert _normalize_source_file(node.to_h()) == _normalize_source_file(case["expect"]["ast"])


@pytest.mark.parametrize("case", REJECTED_CASES, ids=[c["id"] for c in REJECTED_CASES])
def test_rejected_case_has_expected_error_position(case: dict[str, Any]) -> None:
    with pytest.raises(IdlSyntaxError) as exc_info:
        parser.parse(case["text"], root=case["root"])
    error = exc_info.value
    assert (error.line, error.column) == (case["expect"]["line"], case["expect"]["column"])


@pytest.mark.parametrize("case", ROUND_TRIP_CASES, ids=[c["id"] for c in ROUND_TRIP_CASES])
def test_round_trip_via_to_idl(case: dict[str, Any]) -> None:
    """Reparsing ``to_idl()`` gives the same tree, ignoring source spans."""
    node = parser.parse(case["text"], root=case["root"])
    reparsed = parser.parse(node.to_idl(), root=case["root"])
    assert _strip_source(reparsed.to_h()) == _strip_source(node.to_h())
