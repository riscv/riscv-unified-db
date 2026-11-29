---
title: Generators
sidebar_position: 2
---

# Generators

The `udb generate` command makes artifacts from the database. Most generators take a
configuration with `-c <name-or-path>`, for example `-c rv64`. The default configuration is `_`
(unconfigured). Run
`uv run udb generate <generator> --help` to see the options of a generator.

| Generator            | Output                                                      |
| -------------------- | ----------------------------------------------------------- |
| `c-encoding`         | Generic C instruction encoding definitions                  |
| `config-c-header`    | A C header for a fully configured architecture              |
| `config-sv-header`   | A SystemVerilog header for a fully configured architecture  |
| `sv-decode`          | A SystemVerilog decode package                              |
| `go-encoding`        | Go instruction encodings                                    |
| `instruction-table`  | The complete instruction table                              |
| `extension-document` | AsciiDoc for one extension, with the necessary assets       |
| `cpp-hart`           | C++ hart and ISS (Trusim) sources                           |
| `profile-configs`    | Configurations for the profiles in `cfgs/profile/`          |
| `schema-bundle`      | Versioned resolved JSON Schemas                             |
| `schema-docs`        | The [Schema Reference](/docs/schemas) pages                 |

Examples:

```bash
uv run udb generate config-c-header -c rv64 -o config.h
uv run udb generate instruction-table
```

## Render documents

`udb render pdf` renders a generated AsciiDoc file to PDF. It uses the official
`asciidoctor-pdf` toolchain, which you must install separately.

## C++ ISS

To generate and build the ISS for a configuration, run `mise run build:hart -c rv64`. The
Trusim README (`src/udb/generators/cpp_hart/runtime/README.md`) tells how to run it.

## Committed generated files

Some generated files are in the repository: the profile configurations, the schema reference
pages, and some test golden files. Run `mise run gen` to regenerate them. Run
`mise run check:generated` to check that they are current.
