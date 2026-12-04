# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Record queries and configured architecture inspection."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Annotated

import typer

from riscv_udb.cli.common import (
    CliError,
    CliState,
    load_architecture,
    load_database,
    run_action,
)
from riscv_udb.cli.output import write_generated_source
from riscv_udb.progress import ProgressCallback


class RecordKind(str, Enum):
    CSR = "csr"
    EXCEPTION_CODE = "exception-code"
    EXTENSION = "extension"
    INSTRUCTION = "instruction"
    INSTRUCTION_OPCODE = "instruction-opcode"
    INSTRUCTION_SUBTYPE = "instruction-subtype"
    INSTRUCTION_TYPE = "instruction-type"
    INSTRUCTION_VARIABLE = "instruction-variable"
    INSTRUCTION_VARIABLE_TYPE = "instruction-variable-type"
    INTERRUPT_CODE = "interrupt-code"
    MANUAL = "manual"
    MANUAL_VERSION = "manual-version"
    PARAMETER = "parameter"
    PROFILE = "profile"
    PROFILE_FAMILY = "profile-family"
    PROFILE_RELEASE = "profile-release"
    REGISTER_FILE = "register-file"


class RecordKinds(str, Enum):
    """Plural record kinds for `list`. Member names match `RecordKind`."""

    CSR = "csrs"
    EXCEPTION_CODE = "exception-codes"
    EXTENSION = "extensions"
    INSTRUCTION = "instructions"
    INSTRUCTION_OPCODE = "instruction-opcodes"
    INSTRUCTION_SUBTYPE = "instruction-subtypes"
    INSTRUCTION_TYPE = "instruction-types"
    INSTRUCTION_VARIABLE = "instruction-variables"
    INSTRUCTION_VARIABLE_TYPE = "instruction-variable-types"
    INTERRUPT_CODE = "interrupt-codes"
    MANUAL = "manuals"
    MANUAL_VERSION = "manual-versions"
    PARAMETER = "parameters"
    PROFILE = "profiles"
    PROFILE_FAMILY = "profile-families"
    PROFILE_RELEASE = "profile-releases"
    REGISTER_FILE = "register-files"


class ListFormat(str, Enum):
    NAMES = "names"
    JSON = "json"
    YAML = "yaml"


class RecordFormat(str, Enum):
    JSON = "json"
    YAML = "yaml"


class ParameterFormat(str, Enum):
    TABLE = "table"
    JSON = "json"
    YAML = "yaml"


class Selection(str, Enum):
    CATALOG = "catalog"
    POSSIBLE = "possible"
    MANDATORY = "mandatory"


inspect_app = typer.Typer(
    help="Inspect a configured architecture.",
    epilog="Example: [bold]riscv-udb inspect extension I -c rv64[/bold]",
    no_args_is_help=True,
)


def register(app: typer.Typer) -> None:
    """Register query commands on the root application."""

    app.command(
        "list",
        help="List database record names.",
        epilog="Example: [bold]riscv-udb list instructions -f json[/bold]",
    )(list_records)
    app.command(
        "show",
        help="Show one complete database record.",
        epilog="Example: [bold]riscv-udb show extension Zvkg -f yaml[/bold]",
    )(show_record)
    app.add_typer(inspect_app, name="inspect")


def list_records(
    context: typer.Context,
    kinds: Annotated[RecordKinds, typer.Argument(metavar="KINDS")],
    format_: Annotated[ListFormat, typer.Option("-f", "--format")] = ListFormat.NAMES,
    output: Annotated[Path | None, typer.Option("-o", "--output")] = None,
) -> None:
    """List sorted record names in text, JSON, or YAML."""

    state = context.ensure_object(CliState)
    kind = RecordKind[kinds.name].value
    run_action(
        context,
        lambda progress: run_list(state, kind, format_.value, output, progress=progress),
    )


def show_record(
    context: typer.Context,
    kind: Annotated[RecordKind, typer.Argument(metavar="KIND")],
    name: str,
    format_: Annotated[RecordFormat, typer.Option("-f", "--format")] = RecordFormat.YAML,
    output: Annotated[Path | None, typer.Option("-o", "--output")] = None,
) -> None:
    """Show a complete record with stable key order."""

    state = context.ensure_object(CliState)
    run_action(
        context,
        lambda progress: run_show(
            state, kind.value, name, format_.value, output, progress=progress
        ),
    )


@inspect_app.command("extension", help="Show a human-readable extension report.")
def inspect_extension(
    context: typer.Context,
    name: str,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
) -> None:
    _inspect(context, "extension", config=config, name=name)


@inspect_app.command("parameter", help="Show a human-readable parameter report.")
def inspect_parameter(
    context: typer.Context,
    name: str,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
) -> None:
    _inspect(context, "parameter", config=config, name=name)


@inspect_app.command("csr", help="Show a human-readable CSR report.")
def inspect_csr(
    context: typer.Context,
    name: str,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
) -> None:
    _inspect(context, "csr", config=config, name=name)


@inspect_app.command("extensions", help="List possible extensions.")
def inspect_extensions(
    context: typer.Context,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
    output: Annotated[Path | None, typer.Option("-o", "--output")] = None,
) -> None:
    _inspect(context, "extensions", config=config, output=output)


@inspect_app.command("parameters", help="Report configurable parameters.")
def inspect_parameters(
    context: typer.Context,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
    extension: Annotated[
        list[str] | None,
        typer.Option("-e", "--extension", help="Filter by defining extension; repeatable."),
    ] = None,
    format_: Annotated[
        ParameterFormat,
        typer.Option("-f", "--format"),
    ] = ParameterFormat.TABLE,
    output: Annotated[Path | None, typer.Option("-o", "--output")] = None,
) -> None:
    _inspect(
        context,
        "parameters",
        config=config,
        extension=list(extension or ()),
        format=format_.value,
        output=output,
    )


@inspect_app.command("csrs", help="List catalog, possible, or mandatory CSRs.")
def inspect_csrs(
    context: typer.Context,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
    selection: Annotated[Selection, typer.Option("--selection")] = Selection.CATALOG,
    output: Annotated[Path | None, typer.Option("-o", "--output")] = None,
) -> None:
    _inspect(
        context,
        "csrs",
        config=config,
        selection=selection.value,
        output=output,
    )


@inspect_app.command(
    "encoding",
    help="Match a hexadecimal encoding against instruction descriptors.",
    epilog="Example: [bold]riscv-udb inspect encoding fff10093 --width 32 --xlen 64[/bold]",
)
def inspect_encoding(
    context: typer.Context,
    encoding: str,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
    width: Annotated[int | None, typer.Option("--width", min=16, max=32)] = None,
    xlen: Annotated[int | None, typer.Option("--xlen", min=32, max=64)] = None,
    selection: Annotated[Selection, typer.Option("--selection")] = Selection.CATALOG,
) -> None:
    if width not in (None, 16, 32):
        raise typer.BadParameter("must be 16 or 32", param_hint="--width")
    if xlen not in (None, 32, 64):
        raise typer.BadParameter("must be 32 or 64", param_hint="--xlen")
    _inspect(
        context,
        "encoding",
        config=config,
        encoding=encoding,
        width=width,
        xlen=xlen,
        selection=selection.value,
    )


def _inspect(context: typer.Context, subject: str, *, config: str, **options: object) -> None:
    state = context.ensure_object(CliState)
    run_action(
        context,
        lambda progress: run_inspect(state, subject, config, progress=progress, **options),
    )


_INTERNAL_KIND = {
    "exception-code": "exception_code",
    "instruction-opcode": "instruction_opcode",
    "instruction-subtype": "instruction_subtype",
    "instruction-type": "instruction_type",
    "instruction-variable": "instruction_variable",
    "instruction-variable-type": "instruction_variable_type",
    "interrupt-code": "interrupt_code",
    "manual-version": "manual version",
    "profile-family": "profile family",
    "profile-release": "profile release",
    "register-file": "register_file",
}


def _kind(value: str) -> str:
    return _INTERNAL_KIND.get(value, value)


def run_list(
    state: CliState,
    kind: str,
    format_: str,
    output: Path | None,
    *,
    progress: ProgressCallback | None = None,
) -> int:
    from riscv_udb.database.serialization import dumps_json, dumps_yaml

    database = load_database(state, progress=progress)
    names = sorted(record.name for record in database.objects(_kind(kind)))
    if format_ == "names":
        text = "".join(f"{name}\n" for name in names)
    elif format_ == "json":
        text = dumps_json(names)
    else:
        text = dumps_yaml(names)
    write_generated_source(text, output, artifact=f"{kind} list", create_parents=True)
    return 0


def run_show(
    state: CliState,
    kind: str,
    name: str,
    format_: str,
    output: Path | None,
    *,
    progress: ProgressCallback | None = None,
) -> int:
    from riscv_udb.database.serialization import dumps_json, dumps_yaml

    database = load_database(state, progress=progress)
    value = database.get(_kind(kind), name).to_dict()
    dumper = dumps_json if format_ == "json" else dumps_yaml
    text = dumper(value, sort_keys=False)
    write_generated_source(text, output, artifact=f"{kind} record", create_parents=True)
    return 0


def run_inspect(
    state: CliState,
    subject: str,
    config: str,
    *,
    progress: ProgressCallback | None = None,
    **options: object,
) -> int:
    from riscv_udb.cli.reports.formatting import ReportError
    from riscv_udb.cli.reports.matching import InstructionMatcher, parse_encoding
    from riscv_udb.cli.reports.reports import (
        ReportBuilder,
        render_csr,
        render_extension,
        render_names,
        render_parameter,
    )

    architecture = load_architecture(state, config, progress=progress)
    builder = ReportBuilder(architecture)
    try:
        if subject == "extension":
            name = str(options["name"])
            text = render_extension(builder.extension(name), name)
        elif subject == "parameter":
            name = str(options["name"])
            text = render_parameter(builder.parameter(name), name)
        elif subject == "csr":
            name = str(options["name"])
            text = render_csr(builder.csr(name), name)
        elif subject == "extensions":
            text = render_names(builder.extensions())
        elif subject == "parameters":
            extensions = options.get("extension") or None
            report = builder.parameters(extensions)
            format_ = str(options["format"])
            text = report.render("ascii" if format_ == "table" else format_)
        elif subject == "csrs":
            text = render_names(builder.csrs(selection=str(options["selection"])))
        else:
            encoding = str(options["encoding"])
            parse_encoding(encoding)
            result = InstructionMatcher(architecture).match(
                encoding,
                width=options.get("width"),
                xlen=options.get("xlen"),
                selection=str(options["selection"]),
            )
            text = result.render()
            if not any(item.matches for item in result.results):
                write_generated_source(text, None, artifact="encoding report")
                return 1
    except ReportError as error:
        raise CliError(str(error), 1) from error
    output = options.get("output")
    write_generated_source(
        text,
        output if isinstance(output, Path) else None,
        artifact=f"{subject} report",
        create_parents=True,
    )
    if subject in ("csr", "extension", "parameter") and text.startswith("Could not find "):
        return 1
    return 0
