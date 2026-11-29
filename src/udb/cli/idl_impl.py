# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Implement the ``udb idl`` commands through the compiler API."""

from __future__ import annotations

import io
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from ..idl import IdlInternalError, IdlSource, parse, parse_expression, parse_instruction_operation
from ..idl.symbols import IdlEnvironment, SymbolTable, Var
from ..idl.types import Type, TypeKind
from ..idl.yaml_source import idl_field_source
from ..source import parse_yaml
from .common import CliError
from .output import write_generated_source


@dataclass(frozen=True)
class _XRegisters:
    name: str = "X"
    register_length: str = "return 64;"
    registers: tuple[str, ...] = tuple(f"x{index}" for index in range(32))


def _binding(text: str) -> tuple[str, str]:
    name, separator, value = text.partition("=")
    if not separator or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) or not value:
        raise CliError("expected an IDL identifier followed by =VALUE")
    return name, value


def _decode_binding(text: str) -> tuple[str, int]:
    name, value = _binding(text)
    if not value.isdecimal() or int(value) <= 0:
        raise CliError("decode width must be a positive decimal integer")
    return name, int(value)


def _symbols(definitions: Sequence[tuple[str, str]]) -> SymbolTable:
    symbols = SymbolTable(IdlEnvironment(register_files=(_XRegisters(),)))
    for name, value in dict(definitions).items():
        expression = parse_expression(value, label=f"<define {name}>")
        expression.type_check(symbols, strict=False)
        symbols.add_unique(name, Var(name, expression.type(symbols), expression.value(symbols)))
    return symbols


def _read_source(path: str, key: str | None = None) -> IdlSource:
    if path == "-":
        raw = getattr(sys.stdin, "buffer", sys.stdin).read()
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    else:
        text = Path(path).read_bytes().decode("utf-8")
    if key is None:
        return IdlSource(text, path)
    try:
        parsed = parse_yaml(text, source=path)
    except YAMLError as error:
        raise CliError(f"{path}: invalid YAML: {error}") from error
    if not isinstance(parsed.value, Mapping) or key not in parsed.value:
        raise CliError(f"{path}: no YAML field {key!r}")
    value = parsed.value[key]
    if not isinstance(value, str):
        raise CliError(f"{path}: YAML field {key!r} must contain an IDL string")
    span = parsed.sources[(key,)]
    single_line_plain = span.style is None and span.start_line == span.end_line
    if single_line_plain or span.style == "|" or value == "":
        return idl_field_source(text, span, value, label=path)
    # Reflowed scalars have snippet coordinates, not enclosing-file coordinates.
    return IdlSource(value, f"{path} [{key}: decoded YAML scalar]")


def _value_text(value: object) -> str:
    if isinstance(value, (list, tuple)):
        return "".join(_value_text(element) for element in value)
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, (str, int)):
        text = str(value)
    else:
        raise IdlInternalError(f"Cannot print IDL value of type {type(value).__name__}")
    return text if text.endswith("\n") else text + "\n"


def _compile_text(source: IdlSource, root: str, format_: str) -> str:
    tree = parse(source.text, root=root, source=source).to_h()
    if format_ == "json":
        return json.dumps(tree, indent=2, ensure_ascii=False) + "\n"
    yaml = YAML(typ="safe")
    yaml.default_flow_style = False
    yaml.explicit_start = True
    output = io.StringIO()
    yaml.dump(tree, output)
    return output.getvalue()


def _write(text: str, output: object) -> None:
    write_generated_source(text, output, artifact="IDL output", create_parents=True)


def run_idl(command: str, **options: object) -> int:
    if command == "compile":
        source = _read_source(str(options["file"]))
        _write(
            _compile_text(source, str(options["root"]), str(options["format"])), options["output"]
        )
        return 0
    symbols = _symbols([_binding(value) for value in options.get("define", [])])
    if command == "eval":
        expression = parse_expression(str(options["expression"]), label="<expression>")
        expression.type_check(symbols, strict=False)
        _write(_value_text(expression.value(symbols)), options["output"])
        return 0
    symbols.push(None)
    for name, width in dict(_decode_binding(value) for value in options.get("var", [])).items():
        symbols.add_unique(name, Var(name, Type(TypeKind.BITS, width=width), decode_var=True))
    source = _read_source(str(options["file"]), options.get("key"))
    operation = parse_instruction_operation(source.text, source=source)
    operation.type_check(symbols, strict=bool(options.get("strict")))
    return 0
