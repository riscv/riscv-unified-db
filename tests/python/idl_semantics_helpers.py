# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Shared helpers for the data-driven IDL semantic tests.

``run_semantic_case`` compiles one corpus case and returns an observation in the format of the
``expect`` entries in ``tests/python/data/idl/statements.json``.
"""

from __future__ import annotations

import contextlib
import io
import warnings
from dataclasses import dataclass
from typing import Any

from udb.idl import (
    IdlInternalError,
    IdlSyntaxError,
    IdlTypeError,
    IdlValueUnknown,
    parse_constraint_body,
    parse_expression,
    parse_for_loop,
    parse_function_body,
    parse_isa,
)
from udb.idl.ast import FunctionDef, Isa
from udb.idl.symbols import IdlEnvironment, SymbolTable, Var
from udb.idl.types import VOID_TYPE, WIDTH_UNKNOWN, Qualifier, Type, TypeKind, XregType

__all__ = [
    "assert_case_matches",
    "compile_constraint",
    "compile_expression",
    "compile_for_loop",
    "compile_func_body",
    "compile_isa",
    "make_symtab",
    "run_semantic_case",
    "type_to_str",
]


@dataclass(frozen=True)
class _RegisterFile:
    name: str
    register_length: str
    registers: tuple[object, ...]


@dataclass(frozen=True)
class _CsrField:
    name: str
    field_width: int
    reset_value: object
    field_type: str
    bases: tuple[int, ...]
    exists: bool

    @property
    def defined_in_all_bases(self) -> bool:
        return set(self.bases) == {32, 64}

    @property
    def defined_in_base32(self) -> bool:
        return 32 in self.bases

    @property
    def defined_in_base64(self) -> bool:
        return 64 in self.bases

    @property
    def base64_only(self) -> bool:
        return self.bases == (64,)

    @property
    def base32_only(self) -> bool:
        return self.bases == (32,)

    def width(self, _xlen: int | None = None) -> int:
        return self.field_width

    def type(self, _xlen: int | None = None) -> str:
        return self.field_type


@dataclass(frozen=True)
class _Csr:
    name: str
    address: int
    max_length: int
    value: object
    fields: tuple[_CsrField, ...]

    def length(self, _base: int | None = None) -> int:
        return self.max_length


def _type_from_spec(spec: Any, mxlen: int | None) -> Type:
    if isinstance(spec, dict):
        return Type(
            TypeKind.ARRAY,
            width=spec["width"],
            sub_type=_type_from_spec(spec["array"], mxlen),
        )
    text = str(spec).strip()
    qualifiers: list[Qualifier] = []
    for word, qualifier in (
        ("const", Qualifier.CONST),
        ("signed", Qualifier.SIGNED),
        ("global", Qualifier.GLOBAL),
        ("known", Qualifier.KNOWN),
    ):
        if text.startswith(f"{word} "):
            qualifiers.append(qualifier)
            text = text.removeprefix(f"{word} ")
    if text.startswith("Bits<") and text.endswith(">"):
        raw_width = text[5:-1]
        width: int | str = WIDTH_UNKNOWN if raw_width == "unknown" else int(raw_width)
        return Type(TypeKind.BITS, width=width, max_width=mxlen or 64, qualifiers=qualifiers)
    if text == "XReg":
        result: Type = XregType(mxlen or 64)
        for qualifier in qualifiers:
            result = result.qualify(qualifier)
        return result
    aliases = {
        "U32": Type(TypeKind.BITS, width=32, qualifiers=qualifiers),
        "U64": Type(TypeKind.BITS, width=64, qualifiers=qualifiers),
        "Boolean": Type(TypeKind.BOOLEAN, qualifiers=qualifiers),
        "String": Type(TypeKind.STRING, qualifiers=qualifiers),
        "void": VOID_TYPE,
        "Void": VOID_TYPE,
    }
    try:
        return aliases[text]
    except KeyError:
        raise AssertionError(f"unsupported test type spec: {spec!r}") from None


def make_symtab(setup: dict[str, Any] | None = None) -> SymbolTable:
    setup = setup or {}
    mxlen = setup.get("mxlen")
    register_files = tuple(
        _RegisterFile(
            rf["name"],
            f"return {rf['width']};",
            tuple(object() for _ in range(rf.get("count", 32))),
        )
        for rf in setup.get("register_files", ())
    )
    csrs = tuple(
        _Csr(
            csr["name"],
            csr["address"],
            csr.get("length", 32),
            csr.get("value"),
            tuple(
                _CsrField(
                    field["name"],
                    field["width"],
                    field.get("value"),
                    field.get("type", "RW" if field.get("value") is None else "RO"),
                    tuple(field.get("bases", (32, 64))),
                    field.get("exists", True),
                )
                for field in csr.get("fields", ())
            ),
        )
        for csr in setup.get("csrs", ())
    )
    possible_xlens = tuple(setup.get("possible_xlens", (32, 64)))
    env = IdlEnvironment(
        mxlen=mxlen,
        possible_xlens_cb=lambda: possible_xlens,
        register_files=register_files,
        csrs=csrs,
    )
    symtab = SymbolTable(env)
    for variable in setup.get("vars", ()):
        if variable.get("scope", "global") == "local" and symtab.levels == 1:
            symtab.push()
        symtab.add_unique(
            variable["name"],
            Var(
                variable["name"],
                _type_from_spec(variable["type"], mxlen),
                variable.get("value"),
            ),
        )
    return symtab


def compile_expression(text: str, symtab: SymbolTable):
    node = parse_expression(text, label="[EXPRESSION]")
    node.type_check(symtab, strict=False)
    return node


def compile_func_body(
    text: str,
    symtab: SymbolTable,
    *,
    return_type: Type | None = None,
    strict: bool = False,
    label: str = "<idl>",
):
    node = parse_function_body(text, label=label)
    check_symtab = symtab.deep_clone()
    check_symtab.push(node)
    if return_type is not None:
        check_symtab.add("__expected_return_type", return_type)
    node.type_check(check_symtab, strict=strict)
    return node


def compile_for_loop(text: str, symtab: SymbolTable, *, strict: bool = False):
    node = parse_for_loop(text, label="[LOOP]")
    node.type_check(symtab, strict=strict)
    return node


def compile_constraint(text: str, symtab: SymbolTable, *, strict: bool = False):
    node = parse_constraint_body(text)
    node.type_check(symtab, strict=strict)
    return node


def compile_isa(
    text: str, symtab: SymbolTable, *, strict: bool = False, label: str = "<idl>"
) -> Isa:
    node = parse_isa(text, label=label)
    node.type_check(symtab, strict=strict)
    return node


def type_to_str(type_: Type) -> str:
    return str(type_)


def _type_facts(type_: Type) -> dict[str, Any]:
    width = None
    if type_.kind in {
        TypeKind.BITS,
        TypeKind.ARRAY,
        TypeKind.BITFIELD,
        TypeKind.CSR,
        TypeKind.ENUM,
    }:
        width = str(type_.width)
    return {
        "text": type_to_str(type_),
        "kind": type_.kind.value,
        "width": width,
        "qualifiers": sorted(qualifier.value for qualifier in type_.qualifiers),
    }


def _encode(value: Any) -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {key: _encode(item) for key, item in value.items()}
    return str(value)


def _observe(call) -> dict[str, Any]:
    try:
        return {"known": True, "value": _encode(call())}
    except IdlValueUnknown as exc:
        return {"known": False, "reason": exc.reason}


def _function_facts(function: FunctionDef, symtab: SymbolTable) -> dict[str, Any]:
    function_symtab = symtab.deep_clone()
    function_symtab.push(function)
    # ``semantic_arguments`` is deliberately isolated here because the
    # syntax node already has an ``arguments`` property.
    arguments = function.semantic_arguments(function_symtab)
    for type_, name in arguments:
        function_symtab.add(name, Var(name, type_))
    return {
        "name": function.name,
        "arguments": [[_type_facts(type_), name] for type_, name in arguments],
        "return_type": _type_facts(function.return_type(function_symtab)),
        "const_eval": function.const_eval(symtab),
        "builtin": function.builtin,
        "generated": function.generated,
        "external": function.external,
    }


def run_semantic_case(case: dict[str, Any]) -> dict[str, Any]:
    """Run one corpus case and return its observation."""

    warnings_buffer = io.StringIO()
    try:
        symtab = make_symtab(case.get("setup"))
        return_type = (
            None
            if case.get("return_type") is None
            else _type_from_spec(case["return_type"], case.get("setup", {}).get("mxlen"))
        )
        with (
            contextlib.redirect_stderr(warnings_buffer),
            warnings.catch_warnings(record=True) as captured_warnings,
        ):
            warnings.simplefilter("always")
            match case["root"]:
                case "function_body":
                    node = compile_func_body(
                        case["text"],
                        symtab,
                        return_type=return_type,
                        strict=case.get("strict", False),
                        label=case.get("id", "<idl>"),
                    )
                case "expression":
                    node = compile_expression(case["text"], symtab)
                    if case.get("strict"):
                        node.type_check(symtab, strict=True)
                case "for_loop":
                    node = compile_for_loop(case["text"], symtab, strict=case.get("strict", False))
                case "constraint_body":
                    node = compile_constraint(
                        case["text"], symtab, strict=case.get("strict", False)
                    )
                case "isa":
                    node = compile_isa(
                        case["text"],
                        symtab,
                        strict=case.get("strict", False),
                        label=case.get("id", "<idl>"),
                    )
                case other:
                    raise AssertionError(f"unsupported semantic test root: {other}")

            observe = case.get("observe", {})
            result: dict[str, Any] = {
                "ok": True,
                "ast_class": f"{type(node).__name__}Ast",
                "to_idl": (
                    "\n".join(definition.to_idl() for definition in node.definitions)
                    if isinstance(node, Isa)
                    else node.to_idl()
                ),
                "warnings": warnings_buffer.getvalue(),
            }
            if observe.get("const_eval"):
                result["const_eval"] = node.const_eval(symtab)
            if observe.get("type"):
                result["type"] = _type_facts(node.type(symtab))
            if observe.get("value"):
                result["value"] = _observe(lambda: node.value(symtab))
            if observe.get("values"):
                result["values"] = _observe(lambda: node.values(symtab))
            if observe.get("constraint_satisfied"):
                result["satisfied"] = node.satisfied(symtab)
            if observe.get("functions"):
                result["functions"] = [
                    _function_facts(function, symtab)
                    for function in node.definitions
                    if isinstance(function, FunctionDef)
                ]

            eval_symtab = symtab.deep_clone()
            if case["root"] == "function_body":
                eval_symtab.push(node)
                if return_type is not None:
                    eval_symtab.add("__expected_return_type", return_type)
            if observe.get("return"):
                result["return_type"] = _type_facts(node.return_type(eval_symtab))
                result["return_value"] = _observe(lambda: node.return_value(eval_symtab))
                result["return_values"] = _observe(lambda: node.return_values(eval_symtab))
            elif observe.get("execute"):
                result["execute"] = _observe(lambda: node.execute(eval_symtab))

            symbols: dict[str, Any] = {}
            for name in observe.get("symbols", ()):
                symbol = eval_symtab.get(name) or symtab.get(name)
                if symbol is None:
                    symbols[name] = None
                elif isinstance(symbol, Var):
                    symbols[name] = {
                        "type": _type_facts(symbol.type),
                        "value": (
                            {"known": False, "reason": ""}
                            if symbol.value is None
                            else {"known": True, "value": _encode(symbol.value)}
                        ),
                        "const_eval": symbol.const_eval,
                        "for_loop_iter": symbol.for_loop_iter,
                    }
                elif isinstance(symbol, Type):
                    symbols[name] = {"type": _type_facts(symbol)}
                else:
                    symbols[name] = {"class": type(symbol).__name__}
            if observe.get("symbols"):
                result["symbols"] = symbols
            warning_messages = dict.fromkeys(str(warning.message) for warning in captured_warnings)
            result["warnings"] = warnings_buffer.getvalue() + "".join(warning_messages)
            return result
    except IdlTypeError as exc:
        return {
            "ok": False,
            "error": "type",
            "message": str(exc).strip(),
        }
    except IdlInternalError as exc:
        return {
            "ok": False,
            "error": "internal",
            "message": str(exc).strip(),
        }
    except IdlValueUnknown as exc:
        return {
            "ok": False,
            "error": "value_unknown",
            "message": str(exc).strip(),
        }
    except IdlSyntaxError as exc:
        return {
            "ok": False,
            "error": "syntax",
            "message": str(exc).strip(),
        }


def assert_case_matches(case: dict[str, Any]) -> None:
    assert run_semantic_case(case) == case["expect"]
