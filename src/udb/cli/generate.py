# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""``udb generate``: commands that write generated files."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Annotated

import typer

from udb import generators
from udb.cli.common import (
    CliError,
    CliState,
    ExternalToolError,
    load_architecture,
    load_database,
    run_action,
)
from udb.cli.output import write_generated_source

generate_app = typer.Typer(
    help="Generate headers, encodings, documents, and the C++ hart.",
    epilog="Example: [bold]udb generate config-header -c rv64 -o config.h[/bold]",
    no_args_is_help=True,
)


def register(app: typer.Typer) -> None:
    app.add_typer(generate_app, name="generate")


class HeaderFormat(str, Enum):
    C = "c"
    SV = "sv"


class EncodingFormat(str, Enum):
    C = "c"
    SV = "sv"
    GO = "go"


class Xlen(str, Enum):
    RV32 = "32"
    RV64 = "64"


Output = Annotated[
    Path | None, typer.Option("-o", "--output", help="Output file (default: stdout).")
]
OutputDir = Annotated[Path, typer.Option("-o", "--output", help="Output directory.")]
Config = Annotated[str, typer.Option("-c", "--config", help="Configuration name or file.")]
Check = Annotated[bool, typer.Option("--check", help="Report differences and write nothing.")]


def _write_file(text: str, output: Path | None, check: bool) -> int:
    changed = write_generated_source(
        text, output, artifact="output", create_parents=True, check=check
    )
    return 1 if changed else 0


def _report(paths: Sequence[PurePosixPath], check: bool) -> int:
    """In check mode, print the paths that differ and fail if there are any."""
    if not check:
        return 0
    for path in paths:
        print(path.as_posix())
    return 1 if paths else 0


@generate_app.command(
    "config-header", help="Generate a header with the parameter values of a full configuration."
)
def config_header(
    context: typer.Context,
    config: Config = "_",
    format: Annotated[HeaderFormat, typer.Option("--format")] = HeaderFormat.C,
    output: Output = None,
    check: Check = False,
) -> None:
    def action(progress):
        architecture = load_architecture(context.ensure_object(CliState), config, progress=progress)
        return _write_file(
            generators.generate_config_header(architecture, format.value), output, check
        )

    run_action(context, action)


@generate_app.command(
    "encoding", help="Generate instruction encodings, CSR addresses, and exception codes."
)
def encoding(
    context: typer.Context,
    format: Annotated[EncodingFormat, typer.Option("--format")] = EncodingFormat.C,
    xlen: Annotated[Xlen | None, typer.Option("--xlen", help="Only RV32 or only RV64.")] = None,
    extension: Annotated[list[str] | None, typer.Option("-e", "--extension")] = None,
    package_name: Annotated[
        str | None,
        typer.Option("--package-name", help="SV package name (default: the output file name)."),
    ] = None,
    output: Output = None,
    check: Check = False,
) -> None:
    if package_name is None:
        package_name = output.stem if output is not None else "riscv_decode_package"

    def action(progress):
        text = generators.generate_encoding(
            load_database(context.ensure_object(CliState), progress=progress),
            format.value,
            xlen=None if xlen is None else int(xlen.value),
            extensions=extension or None,
            package_name=package_name,
        )
        return _write_file(text, output, check)

    run_action(context, action)


@generate_app.command("instruction-table", help="Generate a table of all instruction encodings.")
def instruction_table(context: typer.Context, output: Output = None, check: Check = False) -> None:
    def action(progress):
        database = load_database(context.ensure_object(CliState), progress=progress)
        return _write_file(generators.generate_instruction_table(database), output, check)

    run_action(context, action)


@generate_app.command(
    "extension-document",
    help="Generate an AsciiDoc document for extensions, with its assets.",
    epilog="Example: [bold]udb generate extension-document -e Zba -o build/Zba[/bold]",
)
def extension_document(
    context: typer.Context,
    output: OutputDir,
    config: Config = "_",
    extension: Annotated[list[str] | None, typer.Option("-e", "--extension")] = None,
    xqci_version: Annotated[
        str | None,
        typer.Option("--xqci-version", help="Document all Xqci extensions of this version."),
    ] = None,
    output_basename: Annotated[str | None, typer.Option("--output-basename")] = None,
    include_implied: Annotated[bool, typer.Option("--include-implied")] = False,
    omit_csr_field_descriptions: Annotated[
        bool, typer.Option("--omit-csr-field-descriptions")
    ] = False,
    revision: Annotated[str, typer.Option("--revision")] = "unknown",
    date_: Annotated[str | None, typer.Option("--date", help="Document date, YYYY-MM-DD.")] = None,
    pdf: Annotated[
        bool, typer.Option("--pdf", help="Also render a PDF. Requires asciidoctor-pdf.")
    ] = False,
    pdf_theme: Annotated[
        Path | None, typer.Option("--pdf-theme", help="asciidoctor-pdf theme file for --pdf.")
    ] = None,
    check: Check = False,
) -> None:
    def action(progress):
        from udb.generators.extension_docs.pdf import PdfToolError
        from udb.generators.extension_docs.xqci import xqci_selectors

        architecture = load_architecture(context.ensure_object(CliState), config, progress=progress)
        extensions = list(extension or ())
        if xqci_version is not None:
            if extensions:
                raise CliError("--xqci-version cannot be combined with --extension")
            extensions = list(xqci_selectors(architecture.database, xqci_version))
        if not extensions:
            raise CliError("extension-document requires --extension or --xqci-version")
        try:
            day = date.fromisoformat(date_) if date_ else None
        except ValueError as error:
            raise CliError(f"invalid --date: {error}") from error
        if pdf_theme and not pdf:
            raise CliError("--pdf-theme requires --pdf")
        try:
            paths = generators.generate_extension_document(
                architecture,
                extensions,
                output,
                include_implied=include_implied,
                csr_field_descriptions=not omit_csr_field_descriptions,
                basename=output_basename,
                revision=revision,
                date=day,
                check=check,
                pdf=pdf,
                pdf_theme=pdf_theme,
                progress=progress,
            )
        except PdfToolError as error:
            raise ExternalToolError(str(error)) from error
        return _report(paths, check)

    run_action(context, action)


@generate_app.command("cpp-hart", help="Generate C++ hart and ISS sources.")
def cpp_hart(
    context: typer.Context,
    output: OutputDir,
    config: Annotated[
        list[str] | None,
        typer.Option("-c", "--config", help="Configuration name or file. Repeat for more harts."),
    ] = None,
    all_configs: Annotated[bool, typer.Option("--all-configs")] = False,
    config_dir: Annotated[
        Path | None,
        typer.Option(
            "--config-dir", help="Directory for --all-configs and for configuration names."
        ),
    ] = None,
    runtime_root: Annotated[Path | None, typer.Option("--runtime-root")] = None,
    build_name: Annotated[str | None, typer.Option("--build-name")] = None,
    build_type: Annotated[str, typer.Option("--build-type")] = "RelWithDebInfo",
    check: Check = False,
) -> None:
    def action(progress):
        state = context.ensure_object(CliState)
        selectors = _hart_selectors(list(config or ()), all_configs, config_dir)
        configurations = [_hart_configuration(state, item, config_dir) for item in selectors]
        overlay_groups = _hart_overlays(configurations, state.overlays)
        databases = {}
        architectures = []
        for configuration, overlays in zip(configurations, overlay_groups, strict=True):
            if overlays not in databases:
                databases[overlays] = load_database(state, overlays=overlays, progress=progress)
            architectures.append(databases[overlays].configure(configuration))
        paths = generators.generate_cpp_hart(
            architectures,
            output,
            build_name=build_name,
            build_type=build_type,
            runtime_root=runtime_root,
            check=check,
        )
        return _report(paths, check)

    run_action(context, action)


def _hart_selectors(selectors: list[str], all_configs: bool, config_dir: Path | None) -> list[str]:
    if bool(selectors) == all_configs:
        raise CliError("select one or more --config values or --all-configs")
    if any("," in selector for selector in selectors):
        raise CliError("repeat --config instead of using comma-separated values")
    if not all_configs:
        return selectors
    if config_dir is None:
        from udb.architecture.configuration import BUNDLED_CONFIGURATIONS

        return list(BUNDLED_CONFIGURATIONS)
    paths = sorted(config_dir.glob("*.yaml"))
    if not paths:
        raise CliError(f"no configuration YAML files found in {config_dir}")
    return [str(path) for path in paths]


def _hart_configuration(state: CliState, selector: str, config_dir: Path | None):
    from udb.architecture.configuration import BUNDLED_CONFIGURATIONS, Configuration
    from udb.database.schema import SchemaStore

    if selector in BUNDLED_CONFIGURATIONS and config_dir is None:
        return Configuration.load(selector)
    path = Path(selector)
    if config_dir is not None and not path.is_file():
        path = config_dir / f"{selector}.yaml"
    store = SchemaStore(state.schema_dir) if state.schema_dir is not None else None
    return Configuration.load(path, schema_store=store)


def _hart_overlays(configurations, overlays: list[Path]) -> list[tuple[Path, ...]]:
    """Give each configuration its declared overlay, matched by name, or all overlays."""
    by_name: dict[str, Path] = {}
    for path in overlays:
        if path.name in by_name:
            raise CliError(f"duplicate --overlay input named {path.name!r}")
        by_name[path.name] = path
    declared = {config.overlay for config in configurations if config.overlay is not None}
    missing = declared - by_name.keys()
    if missing:
        raise CliError("missing --overlay input for " + ", ".join(sorted(missing)))
    if declared and all(config.overlay is not None for config in configurations):
        unused = by_name.keys() - declared
        if unused:
            raise CliError("unused --overlay input: " + ", ".join(sorted(unused)))
    return [
        (by_name[config.overlay],) if config.overlay is not None else tuple(overlays)
        for config in configurations
    ]


@generate_app.command("profile-configs", help="Generate a configuration file for each profile.")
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
        return _report(paths, check)

    run_action(context, action)


@generate_app.command(
    "resolved-database", help="Generate the resolved database as a tree of YAML files."
)
def resolved_database(context: typer.Context, output: OutputDir, check: Check = False) -> None:
    def action(progress):
        database = load_database(context.ensure_object(CliState), progress=progress)
        return _report(database.write(output, check=check), check)

    run_action(context, action)


@generate_app.command("schema-docs", help="Generate the schema documentation pages.")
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
            raise CliError("generate schema-docs does not accept ISA database options")
        paths = generators.generate_schema_docs(
            output, schemas=state.schema_dir, replace_current=replace_current, check=check
        )
        return _report(paths, check)

    run_action(context, action)


@generate_app.command(
    "schema-bundle", help="Generate the JSON Schemas with all references resolved."
)
def schema_bundle(context: typer.Context, output: OutputDir, check: Check = False) -> None:
    def action(progress):
        paths = generators.generate_schema_bundle(
            output, schemas=context.ensure_object(CliState).schema_dir, check=check
        )
        return _report(paths, check)

    run_action(context, action)
