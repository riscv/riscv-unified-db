# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""``riscv-udb dev``: commands that update generated files in the repository."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Annotated

import typer

from riscv_udb import generators
from riscv_udb.cli.common import (
    CliError,
    CliState,
    load_database,
    reject_database_options,
    run_action,
)
from riscv_udb.cli.generate import Check, OutputDir, report_paths
from riscv_udb.progress import ProgressCallback
from riscv_udb.resources import is_wheel_install


class LayoutCollection(str, Enum):
    STANDARD = "standard"
    QC_IU = "qc-iu"


dev_app = typer.Typer(
    help="Update generated files in a repository checkout (for maintainers).",
    epilog="[bold]mise run gen[/bold] runs layouts, profile-configs, and schema-docs.",
    no_args_is_help=True,
)


def register(app: typer.Typer) -> None:
    # Wheel users have no checkout to update, so keep the commands out of their help.
    app.add_typer(dev_app, name="dev", hidden=is_wheel_install())


@dev_app.command(
    "layouts",
    help="Generate architecture files from layout templates.",
    epilog="Example: [bold]riscv-udb dev layouts --root . --check[/bold]",
)
def layouts(
    context: typer.Context,
    root: Annotated[Path, typer.Option("--root")] = Path("."),
    source_root: Annotated[Path | None, typer.Option("--source-root")] = None,
    collection: Annotated[
        list[LayoutCollection] | None,
        typer.Option("--collection"),
    ] = None,
    check: Annotated[bool, typer.Option("--check")] = False,
) -> None:
    state = context.ensure_object(CliState)

    def action(progress):
        reject_database_options(state, "dev layouts")
        return run_layouts(
            root,
            source_root=source_root,
            collections=[item.value for item in collection or ()],
            check=check,
            progress=progress,
        )

    run_action(context, action)


def run_layouts(
    root: Path,
    *,
    source_root: Path | None,
    collections: list[str],
    check: bool,
    progress: ProgressCallback | None = None,
) -> int:
    from riscv_udb.generators.layout_collections import get_layout_collection
    from riscv_udb.generators.layouts import generate_layouts

    names = collections or ["standard"]
    selected = tuple(get_layout_collection("qc_iu" if name == "qc-iu" else name) for name in names)
    drift = generate_layouts(
        root,
        source_root=source_root,
        collections=selected,
        check=check,
        progress=progress,
    )
    if check:
        for path in drift:
            print(path)
    return 1 if check and drift else 0


@dev_app.command("profile-configs", help="Generate a configuration file for each profile.")
def profile_configs(
    context: typer.Context,
    output: OutputDir,
    profile: Annotated[
        list[str] | None, typer.Option("--profile", help="Only this profile. Repeat for more.")
    ] = None,
    check: Check = False,
) -> None:
    def action(progress):
        database = load_database(context.ensure_object(CliState), progress=progress)
        paths = generators.generate_profile_configs(
            database, output, profiles=profile or None, check=check
        )
        return report_paths(paths, check)

    run_action(context, action)


@dev_app.command("schema-docs", help="Generate the schema documentation pages.")
def schema_docs(
    context: typer.Context,
    output: OutputDir,
    replace_current: Annotated[
        bool,
        typer.Option(
            "--replace-current", help="Write the pages of the current schema versions again."
        ),
    ] = False,
    check: Check = False,
) -> None:
    def action(progress):
        state = context.ensure_object(CliState)
        if state.database is not None or state.overlays:
            raise CliError("dev schema-docs does not accept ISA database options")
        paths = generators.generate_schema_docs(
            output, schemas=state.schema_dir, replace_current=replace_current, check=check
        )
        return report_paths(paths, check)

    run_action(context, action)


@dev_app.command("schema-bundle", help="Generate the JSON Schemas with all references resolved.")
def schema_bundle(context: typer.Context, output: OutputDir, check: Check = False) -> None:
    def action(progress):
        paths = generators.generate_schema_bundle(
            output, schemas=context.ensure_object(CliState).schema_dir, check=check
        )
        return report_paths(paths, check)

    run_action(context, action)
