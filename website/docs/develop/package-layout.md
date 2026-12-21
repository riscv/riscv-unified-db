---
title: Package layout
sidebar_position: 2
---

# Package layout

This page is for developers who change the `riscv_udb` Python package. Users need only the
[public API](../use/python-api.md).

The data goes through the packages in this order:

```text
YAML files ──► database ──► architecture (with conditions) ──► generators, cli
                              │
                              └─ compiler ──► idl
```

| Package                       | What it does                                                                                                                                                                  |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `riscv_udb.database`                | Reads the YAML files, applies overlays, expands `$inherits`, and gives typed records. Validates records against the JSON schemas. Knows nothing about configurations.        |
| `riscv_udb.conditions`              | The logic of `definedBy` and other conditions: parsing, three-valued evaluation, parameter domains, and the Z3 solver.                                                       |
| `riscv_udb.architecture`            | One configured architecture. A `Configuration` declares the extensions and parameters of a design. A `ConfiguredArchitecture` answers "is this present in this design?".    |
| `riscv_udb.architecture.compiler`   | Compiles the IDL code of the data (instructions, CSRs, functions) for one configuration.                                                                                     |
| `riscv_udb.idl`                     | The IDL language: parser, syntax tree, types, and passes. It does not depend on the data.                                                                                    |
| `riscv_udb.generators`              | Writes files: configuration headers, encodings, the instruction table, extension documents, schema documentation, profile configurations, and the C++ hart.                  |
| `riscv_udb.cli`                     | The `riscv-udb` command. Each command group has one module.                                                                                                                         |

The modules at the top of the package are used by all packages: `errors` (the error
classes), `versions` (RISC-V versions and requirements), `source` (YAML parsing with source
locations), `resources` (the location of the bundled data), `progress` (progress
events), and `copies` (read-only and plain deep copies of YAML data).

## Rules

- Only the names in `riscv_udb.__all__`, `riscv_udb.idl.__all__`, and `riscv_udb.generators.__all__` are
  public. Everything else can change.
- An `__init__.py` file has only imports, `__lazy_modules__`, and `__all__`. Put code in regular modules.
- An `__init__.py` file lists the modules it imports in `__lazy_modules__`. Python 3.15 and
  later import each module when a name from it is first used. Older versions ignore the list.
  `tests/python/test_lazy_modules.py` checks the lists.
- A regular module imports a large module that it seldom uses in the function that uses it.
- Use absolute imports (`from riscv_udb.database import ...`). Ruff enforces this.
- A package can import from the packages to its left in the diagram, not from the
  packages to its right. The one exception is `Database.configure()`, which makes a
  `ConfiguredArchitecture`.
