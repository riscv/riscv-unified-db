# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Architecture source authoring commands."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Annotated

import typer

from ..progress import ProgressCallback
from .common import (
    CliState,
    reject_database_options,
    run_action,
)


class LayoutCollection(str, Enum):
    STANDARD = "standard"
    QC_IU = "qc-iu"


author_app = typer.Typer(help="Author database source files.", no_args_is_help=True)


def register(app: typer.Typer) -> None:
    app.add_typer(author_app, name="author")


@author_app.command(
    "layouts",
    help="Generate architecture files from Python-native layout templates.",
    epilog="Example: [bold]udb author layouts --root . --check[/bold]",
)
def author_layouts(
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
        reject_database_options(state, "author layouts")
        return run_author(
            root,
            source_root=source_root,
            collections=[item.value for item in collection or ()],
            check=check,
            progress=progress,
        )

    run_action(context, action)


def run_author(
    root: Path,
    *,
    source_root: Path | None,
    collections: list[str],
    check: bool,
    progress: ProgressCallback | None = None,
) -> int:
    from ..generators.layout_collections import get_layout_collection
    from ..generators.layouts import generate_layouts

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
