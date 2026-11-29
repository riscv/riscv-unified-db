# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Data-driven tests for IDL expression type checking and evaluation.

Each case in ``tests/python/data/idl/expressions.json`` has a reviewed expectation.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from udb.idl import parser
from udb.idl.ast import UnknownLiteral
from udb.idl.errors import IdlInternalError, IdlSyntaxError, IdlTypeError, IdlValueUnknown
from udb.idl.symbols import EnumDef, IdlEnvironment, SymbolTable, Var
from udb.idl.types import BitfieldType, StructType, Type, TypeKind

DATA_FILE = Path(__file__).parent / "data" / "idl" / "expressions.json"
IDL_DATA_DIR = DATA_FILE.parent

# Error messages embed "In file <label>". The expectations use this label.
EXPRESSION_LABEL = "[EXPRESSION]"


def _load_cases() -> list[dict[str, Any]]:
    doc = json.loads(DATA_FILE.read_text())
    cases = doc["cases"]
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "duplicate case ids in expressions.json"
    return cases


CASES = _load_cases()


def _enum_def(spec: dict[str, Any]) -> EnumDef:
    elements = spec["elements"]
    return EnumDef(
        name=spec["name"],
        element_names=tuple(elements.keys()),
        element_values=tuple(elements.values()),
    )


def _bind(symtab: SymbolTable, name: str, value: Any) -> None:
    """Bind ``name`` in a pushed scope."""
    if isinstance(value, bool):
        symtab.add(name, Var(name, Type(TypeKind.BOOLEAN), value))
    elif isinstance(value, int):
        width = value.bit_length() or 1
        symtab.add(name, Var(name, Type(TypeKind.BITS, width=width), value))
    elif isinstance(value, str):
        symtab.add(name, Var(name, Type(TypeKind.STRING), value))
    elif isinstance(value, dict) and "bitfield" in value:
        spec = value["bitfield"]
        fields = spec["fields"]
        bf = BitfieldType(
            spec["name"],
            spec["width"],
            tuple(fields.keys()),
            tuple(range(lo, hi + 1) for lo, hi in fields.values()),
        )
        symtab.add(name, Var(name, bf, value["value"]))
    elif isinstance(value, dict) and "struct" in value:
        spec = value["struct"]
        members = spec["members"]
        st = StructType(
            spec["name"],
            tuple(Type(TypeKind.BITS, width=w) for w in members.values()),
            tuple(members.keys()),
        )
        symtab.add(name, Var(name, st, value["value"]))
    else:
        raise TypeError(f"unsupported parameter {name}: {value!r}")


def _build_symtab(case: dict[str, Any]) -> SymbolTable:
    builtin_enums = tuple(_enum_def(spec) for spec in case.get("enums", []))
    symtab = SymbolTable(IdlEnvironment(builtin_enums=builtin_enums))
    params = case.get("params", {})
    if params:
        symtab.push(None)
        for name, value in params.items():
            _bind(symtab, name, value)
    return symtab


def _encode(value: Any) -> Any:
    """Encode a value for comparison: integers (not bools) and unknown literals become strings."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return str(value)
    if isinstance(value, UnknownLiteral):
        return str(value)
    if isinstance(value, list):
        return [_encode(v) for v in value]
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    return value


def _width_field(t: Type) -> Any:
    if t.kind != TypeKind.BITS:
        return None
    width = t.width
    return width if isinstance(width, int) else str(width)


def _evaluate(case: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one case and return a result in the expectation format."""
    symtab = _build_symtab(case)
    try:
        node = parser.parse_expression(case["text"], label=EXPRESSION_LABEL)
        node.type_check(symtab, strict=False)
        t = node.type(symtab)

        known = True
        value: Any = None
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                value = node.value(symtab)
            except IdlValueUnknown:
                known = False
            warning_text = "".join(str(w.message) for w in caught)

        return {
            "ok": True,
            "type": str(t),
            "kind": str(t.kind),
            "width": _width_field(t),
            "qualifiers": sorted(q.value for q in t.qualifiers),
            "value": _encode(value) if known else None,
            "value_known": known,
            "to_idl": node.to_idl(),
            "warnings": warning_text,
        }
    except IdlTypeError as e:
        return {"ok": False, "error": "type", "message": e.message}
    except IdlInternalError as e:
        return {"ok": False, "error": "internal", "message": e.message}
    except IdlSyntaxError as e:
        return {"ok": False, "error": "syntax", "message": str(e)}


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_expression_case(case: dict[str, Any]) -> None:
    assert _evaluate(case) == case["expect"]


def _yaml_entries(filename: str) -> list[dict[str, Any]]:
    document = YAML(typ="safe").load((IDL_DATA_DIR / filename).read_text(encoding="utf-8"))
    return document["tests"]


def _bind_fixture_value(symtab: SymbolTable, name: str, value: Any) -> None:
    if isinstance(value, bool):
        symtab.add(name, Var(name, Type(TypeKind.BOOLEAN), value))
    elif isinstance(value, int):
        symtab.add(name, Var(name, Type(TypeKind.BITS, width=value.bit_length() or 1), value))
    elif isinstance(value, str):
        symtab.add(name, Var(name, Type(TypeKind.STRING), value))
    else:
        raise TypeError(f"Unexpected fixture value for {name}: {value!r}")


def _run_expression_fixture(entries: list[dict[str, Any]]) -> None:
    for index, entry in enumerate(entries):
        symtab = SymbolTable(IdlEnvironment())
        if "p" in entry:
            symtab.push(None)
            for name, value in entry["p"].items():
                _bind_fixture_value(symtab, name, value)

        expression = parser.parse_expression(entry["e"], label=EXPRESSION_LABEL)
        expression.type_check(symtab, strict=False)
        expected = parser.parse_expression(entry["="], label=EXPRESSION_LABEL)
        expected.type_check(symtab, strict=False)

        assert expression.value(symtab) == expected.value(symtab), (
            f"entry {index} ({entry.get('d', entry['e'])!r})"
        )


def test_literals_fixture_self_consistency() -> None:
    _run_expression_fixture(_yaml_entries("literals.yaml"))


def test_expressions_fixture_self_consistency() -> None:
    _run_expression_fixture(_yaml_entries("expressions.yaml"))


# --- Regressions from the slice 14 cross-family review ---------------------------------------


def _eval(text: str, symtab: SymbolTable) -> tuple[str, Any]:
    node = parser.parse_expression(text, label=EXPRESSION_LABEL)
    node.type_check(symtab, strict=False)
    return str(node.type(symtab)), node.value(symtab)


def test_id_type_follows_the_current_scope() -> None:
    # An identifier's type is not memoized, so a shadowing binding changes the type.
    node = parser.parse_expression("a + 1", label=EXPRESSION_LABEL)
    symtab = SymbolTable(IdlEnvironment())
    symtab.push(None)
    symtab.add("a", Var("a", Type(TypeKind.BITS, width=2), 2))
    assert (str(node.type(symtab)), node.value(symtab)) == ("Bits<2>", 3)
    symtab.push(None)
    symtab.add("a", Var("a", Type(TypeKind.BITS, width=8), 128))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert (str(node.type(symtab)), node.value(symtab)) == ("Bits<8>", 129)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A negative shift count reverses the shift direction.
        ("$signed(8'd255) << $signed(8'd255)", -1),
        ("$signed(8'd254) >> $signed(8'd255)", -4),
        # A negative bit index reads 0.
        ("8'd255[$signed(8'd255)]", 0),
        # Arithmetic shift with a negative count.
        ("$signed(8'd255) >>> $signed(8'd255)", -2),
        ("8'd128 >>> $signed(8'd255)", -256),
    ],
)
def test_negative_shift_amounts(text: str, expected: int) -> None:
    symtab = SymbolTable(IdlEnvironment())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert _eval(text, symtab)[1] == expected


@pytest.mark.parametrize(
    "text",
    [
        *(
            f"4'b10x1 {op} 4'd1"
            for op in ["+", "-", "*", "/", "%", "^", ">>", ">>>", "<", ">", ">="]
        ),
        *(f"4'd1 {op} 4'b10x1" for op in ["+", "&", "|", "<", "<=", ">>>"]),
    ],
)
def test_unknown_bit_operands_give_an_unknown_value(text: str) -> None:
    symtab = SymbolTable(IdlEnvironment())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with pytest.raises(IdlValueUnknown):
            _eval(text, symtab)


def test_shifting_unknown_bits_truncates_both_masks() -> None:
    symtab = SymbolTable(IdlEnvironment())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert _eval("4'b10x1 << 4'd4", symtab)[1] == 0


def test_unsized_unknown_bit_literal_evaluates_to_its_partial_value() -> None:
    # The unsized literal gives the same partially known value as the sized literal.
    symtab = SymbolTable(IdlEnvironment())
    unsized = parser.parse_expression("'b10x1", label=EXPRESSION_LABEL)
    sized = parser.parse_expression("4'b10x1", label=EXPRESSION_LABEL)
    assert isinstance(unsized.value(symtab), UnknownLiteral)
    assert unsized.value(symtab) == sized.value(symtab)
