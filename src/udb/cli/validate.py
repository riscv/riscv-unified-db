# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""``udb validate``: database and architecture checks."""

from __future__ import annotations

import sys
from enum import Enum
from typing import Annotated

import typer

from udb.cli.common import CliState, load_architecture, load_database, run_action, use_color
from udb.progress import ProgressCallback, report_progress


class XlenSelection(str, Enum):
    RV32 = "32"
    RV64 = "64"
    ALL = "all"


validate_app = typer.Typer(
    help="Validate database and architecture invariants.",
    epilog="Example: [bold]udb validate cfg -c rv64[/bold]",
    no_args_is_help=True,
)


def register(app: typer.Typer) -> None:
    app.add_typer(validate_app, name="validate")


def _validate(context: typer.Context, kind: str, **options: object) -> None:
    state = context.ensure_object(CliState)
    run_action(
        context,
        lambda progress: run_validation(state, kind, progress=progress, **options),
    )


@validate_app.command("data", help="Resolve and schema-validate every selected document.")
def validate_data(context: typer.Context) -> None:
    _validate(context, "data")


@validate_app.command("cfg", help="Check configuration satisfiability and completeness.")
def validate_cfg(
    context: typer.Context,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
    strict_partial: Annotated[
        bool,
        typer.Option("--strict-partial", help="Require every configurable choice to be fixed."),
    ] = False,
) -> None:
    _validate(context, "cfg", config=config, strict_partial=strict_partial)


@validate_app.command("encodings", help="Report fixed-bit instruction encoding conflicts.")
def validate_encodings(
    context: typer.Context,
    xlen: Annotated[XlenSelection, typer.Option("--xlen")] = XlenSelection.ALL,
) -> None:
    _validate(context, "encodings", config="_", xlen=xlen.value)


@validate_app.command("csrs", help="Report direct and indirect CSR address conflicts.")
def validate_csrs(
    context: typer.Context,
    xlen: Annotated[XlenSelection, typer.Option("--xlen")] = XlenSelection.ALL,
) -> None:
    _validate(context, "csrs", config="_", xlen=xlen.value)


@validate_app.command("idl", help="Parse and type-check available architecture IDL.")
def validate_idl(
    context: typer.Context,
    config: Annotated[str, typer.Option("-c", "--config")] = "_",
) -> None:
    _validate(context, "idl", config=config)


def _style_names(text: str) -> str:
    """Replace each `name` with the name in bold cyan."""
    parts = text.split("`")
    if len(parts) % 2 == 0:
        return text
    for index in range(1, len(parts), 2):
        parts[index] = typer.style(parts[index], fg="cyan", bold=True)
    return "".join(parts)


def _style_diagnostic(line: str) -> str:
    """Make headings bold, names cyan, and file locations dim."""
    if not line.startswith(" "):
        return typer.style(line, bold=True) if "`" not in line else _style_names(line)
    text, separator, location = line.rpartition(" [")
    if not separator or not line.endswith("]"):
        return _style_names(line)
    return _style_names(text) + typer.style(separator + location, dim=True)


def _xlen_values(value: str) -> tuple[int, ...]:
    return (32, 64) if value == "all" else (int(value),)


def run_validation(
    state: CliState,
    validation: str,
    *,
    progress: ProgressCallback | None = None,
    **options: object,
) -> int:
    from udb.architecture.configuration import ConfigurationKind
    from udb.architecture.configured import ArchitectureCheckStatus
    from udb.architecture.diagnostics import format_check_diagnostics
    from udb.architecture.encoding import OverlapKind

    if validation == "data":
        database = load_database(state, progress=progress)
        report_progress(progress, "validation", "Validating database", completed=0, total=1)
        database.validate(progress=progress)
        report_progress(
            progress,
            "validation",
            "Validating database",
            completed=1,
            total=1,
            finished=True,
        )
        return 0
    config = str(options.get("config", "_"))
    architecture = load_architecture(state, config, progress=progress)
    if validation == "cfg":
        result = architecture.check()
        incomplete = False
        if result.status is ArchitectureCheckStatus.VALID and options.get("strict_partial"):
            incomplete = architecture.kind is not ConfigurationKind.FULL and (
                bool(architecture.parameters_without_values)
                or {item.name for item in architecture.possible_extensions}
                != {item.name for item in architecture.mandatory_extensions}
            )
        if incomplete:
            status, color = "is valid but not complete", "yellow"
        else:
            status, color = {
                ArchitectureCheckStatus.VALID: ("is valid", "green"),
                ArchitectureCheckStatus.UNSAT: ("is not valid", "red"),
                ArchitectureCheckStatus.DEFERRED: ("could not be fully checked", "yellow"),
            }[result.status]
        if use_color(sys.stdout):
            name = typer.style(architecture.name, fg="cyan", bold=True)
            header = typer.style("Configuration ", fg=color, bold=True) + name
            header += typer.style(f" {status}", fg=color, bold=True)
        else:
            header = f"Configuration `{architecture.name}` {status}"
        print(header, flush=True)
        styled = use_color(sys.stderr)
        for line in format_check_diagnostics(architecture, result):
            print(_style_diagnostic(line) if styled else line, file=sys.stderr)
        if incomplete or result.status is ArchitectureCheckStatus.UNSAT:
            return 1
        return 0 if result.status is ArchitectureCheckStatus.VALID else 2
    if validation in ("encodings", "csrs"):
        report_progress(progress, "validation", f"Validating {validation}", completed=0, total=1)
        overlaps = (
            architecture.encoding_overlaps(architecture.database.instructions)
            if validation == "encodings"
            else architecture.csr_address_overlaps(architecture.database.csrs)
        )
        selected = [
            overlap
            for overlap in overlaps
            if overlap.xlen in _xlen_values(str(options["xlen"]))
            and overlap.kind is not OverlapKind.ALIAS
        ]
        for overlap in selected:
            suffix = ""
            if validation == "csrs":
                suffix = f" at {overlap.key.space}:{overlap.key.address:#x}"
            print(
                f"RV{overlap.xlen}: {overlap.left.name} conflicts with "
                f"{overlap.right.name}{suffix} ({overlap.kind.value})"
            )
        report_progress(
            progress,
            "validation",
            f"Validating {validation}",
            completed=1,
            total=1,
            finished=True,
        )
        return 1 if selected else 0
    return _validate_idl(architecture, progress)


def _validate_idl(architecture, progress: ProgressCallback | None) -> int:
    from udb.architecture.compiler.compile import ArchitectureCompiler

    report_progress(progress, "validation", "Type-checking IDL", completed=0, total=1)
    result = ArchitectureCompiler(architecture).type_check()
    report_progress(
        progress, "validation", "Type-checking IDL", completed=1, total=1, finished=True
    )
    for item in result.diagnostics:
        print(f"{item.context}: {item.error}")
    return 1 if result.diagnostics else 0
