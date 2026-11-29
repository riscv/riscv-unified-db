---
title: For Developers
sidebar_position: 3
---

# Getting Started for Developers

This guide tells how to work on the `udb` Python package, the generators, and the tools.

## Set up a checkout

Development uses [mise](https://mise.jdx.dev). Install mise, then run these commands:

```bash
git clone https://github.com/riscv/riscv-unified-db.git
cd riscv-unified-db
mise install       # install uv, Node.js, prek, CMake, and the shell linters
mise run setup     # install Python dependencies and the pre-commit hooks
mise run test      # run the default tests
```

In a checkout, run the `udb` command with `uv run udb ...`.

## Common tasks

Run `mise tasks` to see all tasks. These are the most common:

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
| `src/udb/`           | Python package: database API, command line, IDL compiler          |
| `src/udb/generators/` | Generators                                                       |
| `tests/`             | Python, native, and ISA tests                                     |
| `website/`               | This documentation site                                           |
| `editors/`           | IDL editor support (VS Code, Eclipse, language server)            |
| `mise-tasks/`        | Longer mise tasks (native builds and tests)                       |

## More information

- [Tools Overview](/docs/tools/overview)
- [Python API](/docs/tools/python-api)
- [The IDL Compiler](/docs/idl/idlc)
- [Contribution guide](https://github.com/riscv/riscv-unified-db/blob/main/CONTRIBUTING.md)
