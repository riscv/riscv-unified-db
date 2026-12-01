---
title: Generators
sidebar_position: 2
---

# Generators

The `udb generate` command makes artifacts from the database. Generators that need a
configuration take `-c <name-or-path>`, for example `-c rv64`. The default configuration is
`_` (unconfigured). Run `uv run udb generate <generator> --help` to see the options of a
generator. Each generator has a Python function, `udb.generators.generate_<generator>` (see
the [Python API](./python-api.md)).

| Generator            | Output                                                                             |
| -------------------- | ---------------------------------------------------------------------------------- |
| `config-header`      | A C (`--format c`) or SystemVerilog (`--format sv`) header for a full configuration |
| `encoding`           | Instruction encodings, CSR addresses, and exception codes as C, SV, or Go          |
| `instruction-table`  | The complete instruction table                                                     |
| `extension-document` | AsciiDoc for extensions, with the necessary assets, and optionally a PDF                                 |
| `cpp-hart`           | C++ hart and ISS (Trusim) sources                                                  |
| `profile-configs`    | Configurations for the profiles in `cfgs/profile/`                                 |
| `schema-bundle`      | Versioned resolved JSON Schemas                                                    |
| `schema-docs`        | The [Schema Reference](/docs/schemas) pages                                        |

Examples:

```bash
uv run udb generate config-header -c rv64 -o config.h
uv run udb generate encoding --format sv --xlen 64 -e I -e M -o decode.svh
uv run udb generate instruction-table
```

The `encoding` formats have the same content. Without `--xlen`, they have RV32 and RV64. An
instruction with a different RV32 encoding then also has an entry with the suffix `_rv32`.
With `-e`, they have the instructions and CSRs whose `definedBy` names a selected extension,
or an extension that it requires (for example, `A` requires `Zaamo` and `Zalrsc`).

## Extension PDFs

`udb generate extension-document --pdf` also writes a PDF of the document. You must install
`asciidoctor-pdf` separately. Qualcomm extensions use the Qualcomm theme, and other extensions
use the RISC-V theme. To use a different theme file, give `--pdf-theme`.

```bash
uv run udb generate extension-document -e Zba -o build/Zba --pdf
```

## C++ ISS

To generate and build the ISS for a configuration, run `mise run build:hart -c rv64`. The
Trusim README (`src/udb/generators/cpp_hart/runtime/README.md`) tells how to run it.

## Committed generated files

Some generated files are in the repository: the profile configurations, the schema reference
pages, and some test golden files. Run `mise run gen` to regenerate them. Run
`mise run check:generated` to check that they are current.
