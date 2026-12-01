![UDB banner](https://raw.githubusercontent.com/riscv/riscv-unified-db/main/website/static/img/udb.svg)

[![REUSE status](https://api.reuse.software/badge/github.com/riscv/riscv-unified-db)](https://api.reuse.software/info/github.com/riscv/riscv-unified-db)

# RISC-V Unified Database

The RISC-V Unified Database (UnifiedDB or UDB) holds the information that describes RISC-V:
extensions, instructions, CSRs, parameters, profiles, and documentation prose. The `udb` tool
queries and validates the data, and generates artifacts from it, such as documentation, headers,
encodings, and a C++ instruction-set simulator.

> [!WARNING]
> This project is under rapid development. Schemas and APIs change frequently. The data in `spec/`
> is a work in progress and can be incorrect. Instruction encodings are checked against LLVM.

- [Documentation site](https://riscv.github.io/riscv-unified-db/)
- [Resolved data and JSON schemas](https://riscv.github.io/riscv-unified-db/docs/getting-started/data)
- [Python API](https://riscv.github.io/riscv-unified-db/docs/tools/python-api)
- [Migrating from Ruby to Python](https://riscv.github.io/riscv-unified-db/docs/getting-started/migrating-from-ruby)
- [Contribution guide](https://github.com/riscv/riscv-unified-db/blob/main/CONTRIBUTING.md)
- [Code of conduct](https://github.com/riscv/riscv-unified-db/blob/main/CODE_OF_CONDUCT.md)

UnifiedDB is an open-source project. Contributors do not need to be members of
[RISC-V International (RVI)](https://riscv.org). The maintainers coordinate with the RISC-V
standard through the
[UnifiedDB Special Interest Group](https://lf-riscv.atlassian.net/wiki/x/iwCsCw) at RVI.

## Use UDB

You need only [uv](https://docs.astral.sh/uv/). The package includes the database, so you do not
need a checkout. The distribution name is `riscv-udb`. The command and the Python import name
are `udb`. Until the first release on PyPI, install from GitHub:

```bash
# Run udb one time
uvx --from git+https://github.com/riscv/riscv-unified-db udb --help

# Or install the udb command
uv tool install git+https://github.com/riscv/riscv-unified-db
udb show instruction add
udb inspect encoding fff10093 --width 32
```

Run `udb --help` at any command level to see the options. To use UDB from Python, see the
[Python API](https://riscv.github.io/riscv-unified-db/docs/tools/python-api).

## Develop UDB

Development uses [mise](https://mise.jdx.dev) for tools and tasks. Install mise, then run these
commands in the repository root:

```bash
mise install       # install uv, Node.js, prek, CMake, and the shell linters
mise run setup     # install Python dependencies and the pre-commit hooks
mise run test      # run the default tests
```

In a checkout, run the `udb` command with `uv run udb ...`.

### Tasks

Run `mise tasks` to see all tasks. These are the most common:

| Task                    | Purpose                                                        |
| ----------------------- | -------------------------------------------------------------- |
| `mise run test`         | Run the default Python tests                                   |
| `mise run test:slow`    | Run the slow Python tests (add pytest paths after `--`)        |
| `mise run lint`         | Run all pre-commit hooks on all files                          |
| `mise run check`        | Run lint, data and IDL checks, and the generated-file check    |
| `mise run gen`          | Regenerate the committed generated files                       |
| `mise run docs:serve`   | Serve the documentation site with live reload                  |
| `mise run build:hart`   | Generate and build the C++ hart model and ISS                  |
| `mise run test:hart`    | Build and run the C++ hart unit tests                          |
| `mise run test:riscv-tests` | Run the riscv-tests suite on the generated ISS             |

### Optional tools

Some tasks need tools that mise does not install:

- C++ hart and ISS: a C++23 compiler (GCC 14 or later, or Clang 17 or later), GMP, and zlib.
- riscv-tests and vector tests: a RISC-V bare-metal GCC (`riscv64-unknown-elf-gcc`). Set
  `RISCV_PREFIX` to use a different one.
- Generated-source tests: `gcc`, `go`, and `verilator`.
- Extension PDF tests: `asciidoctor-pdf`.
- IDL language server (`editors/eclipse`): Java 21 and Maven.

Tests that need a missing tool are skipped.

## Repository layout

| Path               | Contents                                                       |
| ------------------ | -------------------------------------------------------------- |
| `spec/std/isa/`    | RISC-V standard data: extensions, instructions, CSRs, profiles |
| `spec/custom/isa/` | Non-standard extensions                                        |
| `spec/schemas/`    | JSON schemas for the data                                      |
| `cfgs/`            | Architecture configurations                                    |
| `src/udb/`         | Python package: API, command line, IDL compiler, generators    |
| `tests/`           | Python, native, and ISA tests                                  |
| `website/`             | Documentation site (Docusaurus)                                |
| `editors/`         | IDL editor support (VS Code, Eclipse, language server)         |
| `mise-tasks/`      | Longer mise tasks (native builds and tests)                    |
| `ext/`             | Git submodules (riscv-tests, LLVM, and others)                 |
| `gen/`             | Generated output (not committed)                               |

All data files are YAML. Each file has a `$schema`, a `kind`, and a `name`. Some data files are
generated from `.layout` templates. Edit the template, then run `mise run gen`.
