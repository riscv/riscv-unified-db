---
title: Use UDB
sidebar_position: 1
---

# Use UDB

The `riscv-udb` command and the `riscv_udb` Python package give the same functions. The package includes
the database, so you do not need a checkout. See [Install and Use UDB](../getting-started/users.md)
to install it.

## Commands

| Command | Use |
| --- | --- |
| `riscv-udb list`, `riscv-udb show` | Read records from the database |
| `riscv-udb inspect` | Ask questions about a [configuration](./configurations.md) |
| `riscv-udb validate cfg` | Check a configuration file |
| `riscv-udb generate` | Write headers, encodings, documents, and more. See [Generators](./generators.md). |
| `riscv-udb idl` | Parse, evaluate, and type-check IDL. See [The IDL Compiler](/docs/idl/idlc). |

Run `riscv-udb --help` at any command level to see the options. Put global options, such as
`--overlay`, before the command name.

## In this section

- [Configurations](./configurations.md): select the extensions and parameters of an
  implementation.
- [Overlays](./overlays.md): add custom extensions or change standard records.
- [Generators](./generators.md): all generators and their options.
- [C++ ISS (Trusim)](./cpp-iss.md): build and run the generated ISS.
- [Python API](./python-api.md): use UDB from Python.
