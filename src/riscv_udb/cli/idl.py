# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Standalone ISA Description Language commands."""

from __future__ import annotations

import io
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from riscv_udb.cli.common import CliError, CliState, reject_database_options, run_action
from riscv_udb.cli.output import write_generated_source

if TYPE_CHECKING:
    from riscv_udb.idl import IdlSource
    from riscv_udb.idl.symbols import SymbolTable


class IdlRoot(str, Enum):
    ISA = "isa"
    FUNCTION_BODY = "function_body"
    INSTRUCTION_OPERATION = "instruction_operation"
    EXPRESSION = "expression"
    CONSTRAINT_BODY = "constraint_body"
    FOR_LOOP = "for_loop"


class IdlFormat(str, Enum):
    YAML = "yaml"
    JSON = "json"


idl_app = typer.Typer(
    help="Compile, evaluate, and type-check IDL.",
    epilog='Example: [bold]riscv-udb idl eval -D XLEN=64 "XLEN / 8"[/bold]',
    no_args_is_help=True,
)
check_app = typer.Typer(help="Type-check standalone IDL.", no_args_is_help=True)


def register(app: typer.Typer) -> None:
    idl_app.add_typer(check_app, name="check")
    app.add_typer(idl_app, name="idl")


def _run(context: typer.Context, command: str, **options: object) -> None:
    state = context.ensure_object(CliState)

    def action(progress):
        del progress
        reject_database_options(state, f"idl {command}")
        return run_idl(command, **options)

    run_action(context, action)


@idl_app.command(
    "compile",
    help="Parse IDL and serialize its syntax tree.",
    epilog="Example: [bold]riscv-udb idl compile functions.isa -f json[/bold]",
)
def compile_idl(
    context: typer.Context,
    file: str,
    root: Annotated[IdlRoot, typer.Option("--root")] = IdlRoot.ISA,
    format_: Annotated[IdlFormat, typer.Option("-f", "--format")] = IdlFormat.YAML,
    output: Annotated[Path, typer.Option("-o", "--output")] = Path("-"),
) -> None:
    _run(
        context,
        "compile",
        file=file,
        root=root.value,
        format=format_.value,
        output=output,
    )


@idl_app.command("eval", help="Evaluate a standalone 64-bit IDL expression.")
def evaluate_idl(
    context: typer.Context,
    expression: str,
    define: Annotated[
        list[str] | None,
        typer.Option("-D", "--define", help="Define NAME=EXPR; repeatable."),
    ] = None,
    output: Annotated[Path, typer.Option("-o", "--output")] = Path("-"),
) -> None:
    _run(
        context,
        "eval",
        expression=expression,
        define=list(define or ()),
        output=output,
    )


@check_app.command("instruction", help="Type-check one instruction operation.")
def check_instruction(
    context: typer.Context,
    file: str,
    define: Annotated[
        list[str] | None,
        typer.Option("-D", "--define", help="Define NAME=EXPR; repeatable."),
    ] = None,
    var: Annotated[
        list[str] | None,
        typer.Option("-d", "--var", help="Declare decode variable NAME=WIDTH; repeatable."),
    ] = None,
    key: Annotated[str | None, typer.Option("--key")] = None,
    strict: Annotated[bool, typer.Option("--strict")] = False,
) -> None:
    _run(
        context,
        "check instruction",
        file=file,
        define=list(define or ()),
        var=list(var or ()),
        key=key,
        strict=strict,
    )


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
    from riscv_udb.idl import parse_expression
    from riscv_udb.idl.symbols import IdlEnvironment, SymbolTable, Var

    symbols = SymbolTable(IdlEnvironment(register_files=(_XRegisters(),)))
    for name, value in dict(definitions).items():
        expression = parse_expression(value, label=f"<define {name}>")
        expression.type_check(symbols, strict=False)
        symbols.add_unique(name, Var(name, expression.type(symbols), expression.value(symbols)))
    return symbols


def _read_source(path: str, key: str | None = None) -> IdlSource:
    from ruamel.yaml.error import YAMLError

    from riscv_udb.idl import IdlSource
    from riscv_udb.idl.yaml_source import idl_field_source
    from riscv_udb.source import parse_yaml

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
    from riscv_udb.idl import IdlInternalError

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
    from ruamel.yaml import YAML

    from riscv_udb.idl import parse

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
    from riscv_udb.idl import parse_expression, parse_instruction_operation
    from riscv_udb.idl.symbols import Var
    from riscv_udb.idl.types import Type, TypeKind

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
