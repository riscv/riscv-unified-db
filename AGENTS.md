<!--
Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
SPDX-License-Identifier: BSD-3-Clause-Clear
-->

# AGENTS.md

Guidance for AI agents that work in this repository.

## Overview

The RISC-V Unified Database (UnifiedDB/UDB) holds the data that describes RISC-V: extensions,
instructions, CSRs, parameters, profiles, and documentation prose. The `riscv_udb` Python package
queries and validates the data and generates artifacts (documentation, headers, encodings, a C++
ISS).

The project is under rapid development. Schemas and APIs change frequently. Data in `spec/` is a
work in progress.

## Setup and commands

```bash
mise install                  # install uv, Node.js, prek, CMake, and the shell linters
mise run setup                # uv sync and install the pre-commit hooks
mise tasks                    # list all tasks
mise run test                 # default Python tests
mise run test:slow -- <paths> # slow Python tests
mise run lint                 # all pre-commit hooks on all files
mise run check                # lint, data/encoding/CSR/IDL checks, generated-file drift
mise run check:idl -c rv64    # type-check IDL for one configuration
mise run gen                  # regenerate committed generated files
uv run riscv-udb --help       # the riscv-udb command
```

Run the command in a checkout as `uv run riscv-udb ...`. Do not set `PYTHONPATH` or call a `.venv`
interpreter directly.

## Layout

- `spec/std/isa/` — RISC-V standard data. `spec/custom/isa/` — custom extensions.
- `spec/schemas/` — JSON schemas for all data.
- `cfgs/` — architecture configurations. `_` is the unconfigured architecture.
- `src/riscv_udb/` — the Python package:
  - `database/` — the resolved database, typed records, YAML resolution, schemas, serialization.
  - `conditions/` — condition expressions, parameter domains, the Z3 solver.
  - `architecture/` — configurations and configured architectures. `architecture/compiler/` compiles
    the architecture's IDL.
  - `idl/` — the IDL language: parser, syntax tree, types, passes.
  - `generators/` — everything that writes files: the C++ hart, extension documents, schema
    docs, headers, encodings, and the layout templates in `spec/`.
  - `cli/` — the `riscv-udb` command and its text reports.
- The public Python API is `riscv_udb.__all__`, `riscv_udb.idl.__all__`, and `riscv_udb.generators.__all__` (see
  `tests/python/test_public_api.py`). All other modules are internal.
- Keep `__init__.py` files to imports and `__all__`. Put code in regular modules.
- `website/docs/develop/package-layout.md` explains each package and the import rules. Use
  absolute imports in `src/riscv_udb`.
- `tests/` — pytest tests (`tests/python/`, `tests/package/`, `tests/llvm/`) and ISA test
  sources (`tests/isa/`). `tests/python/` has one directory for each package area. Each area
  keeps its test data and goldens in its own `data/` directory.
- `mise-tasks/` — mise file tasks (native builds and tests). `editors/eclipse/` and
  `editors/vscode/` — IDL editor support. `.github/scripts/` — CI scripts (Pages, schema publishing).
- `website/` — Docusaurus documentation site. `website/docs/use/python-api.md` — Python API guide.
- `gen/` — generated output (not committed). `ext/` — git submodules.

## Data model

All data is YAML with JSON schema validation. Every file starts with:

```yaml
$schema: "<schema-name>.json#"
kind: <object-type>
name: <unique-name>
```

- Extensions: `spec/std/isa/ext/<Name>.yaml`
- Instructions: `spec/std/isa/inst/<Extension>/<name>.yaml`
- CSRs: `spec/std/isa/csr/<Extension>/<name>.yaml`
- Profiles: `spec/std/isa/profile/`, `profile_release/`, `profile_family/`

Some files are generated from `.layout` templates (AMO variants, HPM counters, PMP registers).
Edit the template and run `mise run gen`. Generated files have a header that names the template.

## IDL

IDL is a C/Verilog-like language that describes instruction and CSR behavior. It appears in YAML
fields whose names end in `()`, mainly `operation()`. The compiler is in `src/riscv_udb/idl/`. The
language documentation is in `website/docs/idl/`.

## Tests

- Mark slow tests with `@pytest.mark.slow`. Mark tests that need an external program with
  `@pytest.mark.needs_tool("<program>")`.
- Golden files: run `mise run gen:goldens` to rewrite them, then review the diff. Tests that use
  the `golden` fixture get the `golden` marker automatically.

## Contributions

- PRs are squash-merged. The PR title and description become the commit message. Keep them
  short. Conventional Commits style is preferred.
- Link issues with `Fixes #<number>` or `Closes #<number>`.
- All commits need a DCO sign-off (`git commit -s`).
- CI (`.github/workflows/regress.yml`) must pass.
