---
title: Set Up a Checkout
sidebar_position: 1
---

# Set Up a Checkout

This guide tells how to work on the `riscv_udb` Python package, the generators, and the tools.

## Install the tools

Development uses [mise](https://mise.jdx.dev). Install mise, then run these commands:

```bash
git clone https://github.com/riscv/riscv-unified-db.git
cd riscv-unified-db
mise install       # install uv, Node.js, prek, CMake, and the shell linters
mise run setup     # install Python dependencies and the pre-commit hooks
mise run test      # run the default tests
```

In a checkout, run the command with `uv run riscv-udb ...`.

## Common tasks

Run `mise tasks` to see all tasks. Short tasks are in `mise.toml`. Longer tasks are shell scripts
in `mise-tasks/`. These are the most common:

| Task                        | Purpose                                                     |
| --------------------------- | ----------------------------------------------------------- |
| `mise run test`             | Run the default Python tests                                |
| `mise run test:slow`        | Run the slow Python tests (add pytest paths after `--`)     |
| `mise run lint`             | Run all pre-commit hooks on all files                       |
| `mise run check`            | Run lint, data and IDL checks, and the generated-file check |
| `mise run gen`              | Regenerate the committed generated files                    |
| `mise run docs:serve`       | Serve this documentation site with live reload              |
| `mise run build:hart`       | Generate and build the C++ hart model and ISS               |
| `mise run test:hart`        | Build and run the C++ hart unit tests                       |
| `mise run test:riscv-tests` | Run the riscv-tests suite on the generated ISS              |

## Code layout

| Path                 | Contents                                                          |
| -------------------- | ----------------------------------------------------------------- |
| `src/riscv_udb/`           | Python package: database API, command line, IDL compiler          |
| `src/riscv_udb/generators/` | Generators                                                       |
| `tests/`             | Python, native, and ISA tests                                     |
| `website/`               | This documentation site                                           |
| `editors/`           | IDL editor support (VS Code, Eclipse, language server)            |
| `mise-tasks/`        | Longer mise tasks (native builds and tests)                       |

## Committed generated files

Some generated files are in the repository: the files made from layout templates, the profile
configurations, the schema reference pages, and some test golden files. Run `mise run gen` to
regenerate them. Run `mise run check:generated` to check that they are current.

`mise run gen` uses the `riscv-udb dev` commands:

| Command | Writes |
| --- | --- |
| `riscv-udb dev layouts` | The architecture files made from `.layout` templates |
| `riscv-udb dev profile-configs` | The profile configurations in `cfgs/profile/` |
| `riscv-udb dev schema-docs` | The [Schema Reference](/docs/schemas) pages |
| `riscv-udb dev schema-bundle` | The versioned, resolved JSON Schemas (for schema releases) |

## More information

- [Package Layout](./package-layout.md): the packages and their import rules
- [Python API](/docs/use/python-api)
- [The IDL Compiler](/docs/idl/idlc)
- [Contribution guide](https://github.com/riscv/riscv-unified-db/blob/main/CONTRIBUTING.md)
