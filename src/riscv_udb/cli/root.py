# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Root application for the installed ``riscv-udb`` and ``udb`` commands."""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

import typer

from riscv_udb.cli import dev, idl, query
from riscv_udb.cli import generate as generation
from riscv_udb.cli import validate as validation
from riscv_udb.cli.common import CliState, print_error, version_callback

_CONTEXT_SETTINGS = {"help_option_names": ["-h", "--help"]}

app = typer.Typer(
    name="riscv-udb",
    help="Explore, validate, and generate artifacts from the RISC-V Unified Database.",
    epilog=(
        "Examples: [bold]riscv-udb list extensions[/bold] · "
        "[bold]riscv-udb inspect encoding fff10093 --width 32[/bold] · "
        "[bold]riscv-udb generate instruction-table[/bold]"
    ),
    add_completion=True,
    no_args_is_help=True,
    rich_markup_mode="rich",
    pretty_exceptions_enable=False,
    context_settings=_CONTEXT_SETTINGS,
)


@app.callback()
def root(
    context: typer.Context,
    database: Annotated[
        Path | None,
        typer.Option(
            "--database",
            help="Explicit ISA database root; defaults to bundled standard ISA data.",
        ),
    ] = None,
    schema_dir: Annotated[
        Path | None,
        typer.Option(
            "--schema-dir",
            help="Schema directory for an explicit database or schema command.",
        ),
    ] = None,
    overlay: Annotated[
        list[Path] | None,
        typer.Option("--overlay", help="ISA overlay directory; repeat in precedence order."),
    ] = None,
    quiet: Annotated[
        bool,
        typer.Option("--quiet", help="Disable progress rendering."),
    ] = False,
    debug: Annotated[
        bool,
        typer.Option("--debug", help="Show tracebacks for unexpected internal errors."),
    ] = False,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=version_callback,
            is_eager=True,
            help="Print the installed package version and exit.",
        ),
    ] = False,
) -> None:
    """Set options shared by commands that consume ISA data."""

    del version
    context.obj = CliState(
        database=database,
        schema_dir=schema_dir,
        overlays=list(overlay or ()),
        quiet=quiet,
        debug=debug,
        database_options_used=database is not None or schema_dir is not None or bool(overlay),
    )


for command_module in (query, validation, idl, generation, dev):
    command_module.register(app)


def _program_name() -> str:
    """Return the command name that the user ran: ``riscv-udb`` or ``udb``."""

    name = Path(sys.argv[0]).stem
    return name if name in {"riscv-udb", "udb"} else "riscv-udb"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the installed command and return its normalized status."""

    from typer._click.exceptions import ClickException

    try:
        result = app(
            args=None if argv is None else list(argv),
            prog_name=_program_name(),
            standalone_mode=False,
        )
        flush = getattr(sys.stdout, "flush", None)
        if flush is not None:
            flush()
        return int(result or 0)
    except ClickException as error:
        print_error(error.format_message())
        return error.exit_code
    except BrokenPipeError as error:
        # The reader closed stdout. Send the rest to /dev/null so that the exit flush is silent.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
        print_error(f"stdout: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
