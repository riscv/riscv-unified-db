---
title: Migrating from Ruby to Python
sidebar_position: 3
---

# Migrating from Ruby to Python

The UDB tools are now one Python package, `riscv-udb`. It replaces the `udb`, `idlc` and
`udb-gen` Ruby tools, the Rake tasks, and the `./do` and `./bin/*` commands. This page covers
what changed and gives the new name for each old command and API.

## Improvements

### For users: easier to install

Users install only the Python package.

- **One install.** You only need [uv](https://docs.astral.sh/uv/) (or Python 3.11 or later and
  `pip`). You do not need Ruby, Bundler, a container, or a checkout of the repository. The
  package includes the database and the schemas.
- **Fewer dependencies.** The package installs everything it needs, including the Z3 solver.
  Only some generators need external programs. For example, `--pdf` needs `asciidoctor-pdf`,
  and the C++ hart build needs a C++23 compiler.

See [Getting Started for Users](./users.md) for install commands.

### For developers: easier to work in a checkout

Spec writers and developers use [mise](https://mise.jdx.dev) and uv in a checkout.

- **Two setup commands.** `mise install` installs the tools: uv, Node.js, prek, CMake and the
  shell linters. `mise run setup` installs Python, the Python dependencies and the pre-commit
  hooks.
- **No Ruby toolchain.** You do not need Ruby, Bundler, the toolchain container or the
  wrappers in `bin/`.
- **One task runner.** `mise run <task>` replaces `./do`, `./bin/regress` and `./bin/chore`.
  Run `mise tasks` to see all tasks.
- **Run the checkout code.** `uv run riscv-udb ...` runs the command from your checkout.

See [Getting Started for Developers](../develop/setup.md) and
[Getting Started for Spec Writers](../data/spec-writers.md).

### For everyone: easier to use

- **One command.** `riscv-udb` replaces `udb`, `idlc`, `udb-gen` and `./bin/generate`. Run
  `riscv-udb --help` at any command level. An installed package also gives `udb` as a short
  name.
- **Faster.** Commands and scripts run faster than with the Ruby tools.
- **Better errors.** `riscv-udb` gives better error messages for invalid configurations.
- **More than one overlay.** Repeat `--overlay`, or give `overlays=[...]` in Python. The
  overlays apply in the order that you give them.
- **Shell completion.** Run `riscv-udb --install-completion`.
- **Structured output.** `riscv-udb list` and `riscv-udb show` work for all kinds of records, with
  `-f json` or `-f yaml`.
- **A Python API.** Scripts import `riscv_udb`, not `Udb::Resolver`. The
  [Python API guide](/docs/use/python-api) gives the details.

## What changed

### Releases

- Versioned releases of `riscv-udb` are published to
  [PyPI](https://pypi.org/project/riscv-udb/).
- Each release is also a [GitHub release](https://github.com/riscv/riscv-unified-db/releases).
  It has the wheel, the sdist, and the resolved database as a `.tar.gz` archive.
- The Ruby gems and the toolchain container get no more releases.
- Schema releases do not change.
- This site publishes the resolved database and the JSON schemas. See
  [Get the Data](./data.md).

### Command line

- Options replace environment variables and Rake arguments. For example, use `-c` in place of
  `CFG=` and `CONFIG=`, and `-o` in place of `OUTPUT_DIR=`. Use `riscv-udb --database <dir>` in place
  of `UDB_ROOT=`.
- A command writes only to the path that you give with `-o`. Without `-o`, a single-file
  generator writes to standard output. Nothing is written to `gen/` unless you ask for it.

### Configurations and overlays

The configuration files have the same format. These things changed in how you select them:

- **Configuration names.** The Ruby tools found any file in `cfgs/` by its name, for example
  `--config qc_iu`. `riscv-udb` knows only the
  [bundled configurations](../use/configurations.md#bundled-configurations): `_`, `rv32`,
  `rv64`, and one for each profile, for example `RVA23U64`. For all other configurations, give
  the path to the file:

  ```bash
  riscv-udb inspect extensions -c rv64                    # a bundled configuration
  riscv-udb validate cfg -c RVA23U64                      # a bundled profile configuration
  riscv-udb inspect extensions -c cfgs/MC100-32.yaml      # a file
  ```

- **Overlays.** The Ruby tools used `arch_overlay` in the configuration to find the overlay. For
  example, `cfgs/qc_iu.yaml` has `arch_overlay: qc_iu`, and the Ruby tools used
  `spec/custom/isa/qc_iu`. Now you must give the overlay directory with `--overlay`, before the
  command name:

  ```bash
  riscv-udb --overlay spec/custom/isa/qc_iu validate idl -c cfgs/qc_iu.yaml
  ```

  If you do not give the overlay, or if the directory name is not `qc_iu`, `riscv-udb` stops with an
  error.

### Data files

Layout files and prose fields use a template language based on a subset of Python in place of
ERB. See [Descriptions](/docs/data/prose).

### Removed generators

These generators have no Python port. The package does not include them, and the documentation
site does not publish their output. Use these sources in their place:

| Removed product                      | Use in its place                                                   |
| ------------------------------------ | ------------------------------------------------------------------ |
| The ISA manual                       | The [RISC-V ISA manual](https://github.com/riscv/riscv-isa-manual) |
| The instruction appendix             | The [RISC-V ISA manual](https://github.com/riscv/riscv-isa-manual) |
| The profile release PDFs and HTML    | The [RISC-V ISA manual](https://github.com/riscv/riscv-isa-manual) |
| The ISA Explorer                     | The [RISC-V ISA Explorer](https://tech.riscv.org/isa-explorer/)    |
| The configuration HTML documentation | `riscv-udb generate extension-document [-c CFG]` for each extension        |
| The PRM PDF                          | No replacement                                                     |
| The Ruby API documentation           | The [Python API guide](/docs/use/python-api)                     |

## Command translation

For the difference between `riscv-udb list`, `riscv-udb show` and `riscv-udb inspect`, see
[Query the database](./users.md#query-the-database).

`CFG` is a configuration name or file. Where `-c` is in brackets, it is optional. Without it,
`riscv-udb` uses `_`, the unconfigured architecture, which includes all of RISC-V.

### `udb` gem

| Ruby                                       | Python                                                                            |
| ------------------------------------------ | --------------------------------------------------------------------------------- |
| `udb version`                              | `riscv-udb --version`                                                                   |
| `riscv-udb validate spec`                        | `riscv-udb validate data`                                                               |
| `riscv-udb validate cfg NAME [--strict_partial]` | `riscv-udb validate cfg -c CFG [--strict-partial]`                                     |
| `riscv-udb show extension NAME`                  | `riscv-udb inspect extension NAME [-c CFG]` (report)<br/>`riscv-udb show extension NAME` (YAML) |
| `riscv-udb show parameter NAME`                  | `riscv-udb inspect parameter NAME [-c CFG]`                                               |
| `riscv-udb list extensions --config CFG`         | `riscv-udb inspect extensions [-c CFG]`                                                   |
| `riscv-udb list parameters [-e EXT...] [-f ...]` | `riscv-udb inspect parameters [-c CFG] [-e EXT]... [-f table\|json\|yaml]`                |
| `riscv-udb list csrs`                            | `riscv-udb inspect csrs [-c CFG]`, or `riscv-udb list csr`                                      |
| `udb disasm HEX`                           | `riscv-udb inspect encoding HEX [-c CFG]`                                                 |

`riscv-udb list KIND` and `riscv-udb show KIND NAME` now work for all kinds of records. They do not use a
configuration.

### `idlc`

| Ruby                                | Python                                              |
| ----------------------------------- | --------------------------------------------------- |
| `idlc compile [--root RULE] FILE`   | `riscv-udb idl compile [--root RULE] FILE`                |
| `idlc eval -DA=5 -DB=10 A+B`        | `riscv-udb idl eval -D A=5 -D B=10 'A+B'`                 |
| `idlc tc inst -k KEY -d xs1=5 FILE` | `riscv-udb idl check instruction --key KEY -d xs1=5 FILE` |

### `udb-gen` and `./bin/generate`

| Ruby                                     | Python                                                     |
| ---------------------------------------- | ---------------------------------------------------------- |
| `udb-gen cfg-c-header -c CFG`            | `riscv-udb generate config-header -c CFG`                        |
| `udb-gen cfg-svh-header -c CFG`          | `riscv-udb generate config-header -c CFG --format sv`            |
| `udb-gen ext-doc EXT... -o DIR`          | `riscv-udb generate extension-document -e EXT... -o DIR [--pdf]` |
| `udb-gen inst-table`                     | `riscv-udb generate instruction-table`                           |
| `udb-gen manual`, `udb-gen isa-explorer` | Removed                                                    |

### Rake tasks (`./do`)

| Ruby                           | Python                                                                  |
| ------------------------------ | ----------------------------------------------------------------------- |
| `./do gen:resolved_arch CFG=_` | `riscv-udb generate resolved-database -o DIR`                                 |
| `./do gen:schemas`             | `riscv-udb dev schema-bundle -o DIR`                                          |
| `./do gen:arch`                | `riscv-udb dev layouts` (also in `mise run gen`)                              |
| `./do gen:cfg`                 | `riscv-udb dev profile-configs -o cfgs/profile` (also in `mise run gen`)      |
| `./do gen:c_header`            | `riscv-udb generate encoding --format c`                                      |
| `./do gen:sverilog`            | `riscv-udb generate encoding --format sv`                                     |
| `./do gen:go`                  | `riscv-udb generate encoding --format go`                                     |
| `./do gen:cpp_hart CONFIG=...` | `riscv-udb generate cpp-hart -c CFG... -o DIR`                                |
| `./do build:iss`               | `mise run build:hart [-c CFG]` (default `rv64`)                                            |
| `./do test:cpp_hart`           | `mise run test:hart`                                                    |
| `./do test:riscv_tests`        | `mise run test:riscv-tests --xlen 32\|64`                               |
| `./do test:riscv_vector_tests` | `mise run test:riscv-vector-tests`                                      |
| `./do test:schema`             | `riscv-udb validate data`                                                     |
| `./do test:idl CFG=...`        | `riscv-udb validate idl [-c CFG]`, or `mise run check:idl [-c CFG]`               |
| `./do test:inst_encodings`     | `riscv-udb validate encodings`                                                |
| `./do test:csrs`               | `riscv-udb validate csrs`                                                     |
| `./do test:llvm`               | `mise run test:llvm`                                                    |
| `./do clean`                   | `mise run clean`                                                        |

### Repository commands

| Ruby                        | Python                               |
| --------------------------- | ------------------------------------ |
| `./bin/setup`               | `mise install` then `mise run setup` |
| `./bin/regress --tag smoke` | `mise run test`                      |
| `./bin/regress --all`       | `mise run check` and `mise run test` |
| `./bin/chore gen all`       | `mise run gen`                       |

See [Getting Started for Developers](../develop/setup.md) for the full task list.

## API translation

### Load a configured architecture

Ruby:

```ruby
require "udb/resolver"
resolver = Udb::Resolver.new
cfg_arch = resolver.cfg_arch_for("rv64")
cfg_arch.possible_extensions.each { |ext| puts ext.name }
```

Python:

```python
from riscv_udb import Database

database = Database.bundled()
arch = database.configure("rv64")
for extension in arch.possible_extensions:
    print(extension.name)
```

For a configuration with an overlay, load the overlay with the database:

```python
database = Database.bundled(overlays=("spec/custom/isa/qc_iu",))
arch = database.configure("cfgs/qc_iu.yaml")
```

### Records

The Ruby `Architecture` accessors are on `Database`. The configuration-specific queries are on
`ConfiguredArchitecture`.

| Ruby                                                       | Python                                                                                |
| ---------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `arch.extensions`, `arch.extension("A")`                   | `database.extensions`, `database.extension("A")`                                      |
| `arch.instructions`, `arch.instruction("add")`             | `database.instructions`, `database.instruction("add")`                                |
| `arch.csrs`, `arch.csr("mstatus")`                         | `database.csrs`, `database.csr("mstatus")`                                            |
| `arch.params`, `arch.param("MXLEN")`                       | `database.parameters`, `database.parameter("MXLEN")`                                  |
| `arch.profiles`, `arch.profile(name)`                      | `database.profiles`, `database.profile(name)`                                         |
| `obj.data`, `obj.name`, `obj.long_name`, `obj.description` | The same names. A record is also a read-only mapping of its YAML: `inst["encoding"]`. |
| `obj.defined_by_condition`                                 | `obj.defined_by`                                                                      |

A lookup of a missing name raises `ObjectNotFoundError`. It does not return `nil`.

### Configured architecture

| Ruby `cfg_arch`                                                     | Python `arch`                                                                    |
| ------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `fully_configured?`, `partially_configured?`, `unconfigured?`       | `arch.kind` (a `ConfigurationKind`)                                              |
| `mxlen`                                                             | `arch.configuration.mxlen`                                                       |
| `param_values["MXLEN"]`                                             | `arch.configuration.params["MXLEN"]`                                             |
| `params_with_value`, `params_without_value`, `out_of_scope_params`  | `parameters_with_values`, `parameters_without_values`, `out_of_scope_parameters` |
| `valid?`, `partial_config_valid?`                                   | `arch.check()` (use `.valid` and `.diagnostics`)                                 |
| `ext?(:S)`                                                          | `arch.extension_presence("S") is QueryPresence.MANDATORY`                        |
| `possible_extensions`, `prohibited_extension_versions`              | `possible_extensions`, `absent_extensions`                                       |
| `possible_extension_versions`                                       | `possible_extension_versions(name)`                                              |
| `implemented_instructions`, `instructions_that_must_be_implemented` | `mandatory_instructions`                                                         |
| `possible_instructions`, `prohibited_instructions`                  | `possible_instructions`, `absent_instructions`                                   |
| `implemented_csrs`, `possible_csrs`                                 | `mandatory_csrs`, `possible_csrs`                                                |
| `implemented_exception_codes`, `implemented_interrupt_codes`        | `possible_exception_codes`, `possible_interrupt_codes`                           |
| `csr.fields`                                                        | `arch.csr_fields(csr)`                                                           |
| `type_check`                                                        | `riscv-udb validate idl [-c CFG]`                                                        |
| `inst.type_checked_operation_ast(xlen)`                             | `arch.instruction_operation(name, effective_xlen=xlen)`                          |
| `csr.type_checked_sw_read_ast`                                      | `arch.csr_behavior(csr)`                                                         |
| `inst.conflicting_instructions(xlen)`                               | `arch.encoding_overlaps()`                                                       |

A presence query returns a `QueryPresence`: `MANDATORY`, `POSSIBLE`, `ABSENT` or `DEFERRED`.
`POSSIBLE` includes the mandatory records.

### Extensions and versions

| Ruby                                                             | Python                                                    |
| ---------------------------------------------------------------- | --------------------------------------------------------- |
| `ext.versions`, `ext.ratified_versions`                          | The same names. Each item is an `ExtensionVersion`.       |
| `ext.min_version`, `ext.max_version`, `ext.min_ratified_version` | The same names                                            |
| `ext_ver.version_spec`, `ext_ver.canonical_version`              | `ext_ver.version`, `ext_ver.canonical`                    |
| `ext_ver.state`, `ext_ver.ratification_date`, `ext_ver.changes`  | The same names                                            |
| `ext_ver.ext_requirements(expand: true)`                         | `arch.implied_extensions("B")` (give the name)            |
| `ext.instructions`, `ext.csrs`                                   | `arch.direct_objects_for_extension("instruction", name)`  |
| `ext.implied_instructions`                                       | `arch.implied_objects_for_extension("instruction", name)` |
| `Udb::VersionSpec.new("1.0")`                                    | `Version.parse("1.0")`                                    |
| `Udb::RequirementSpec.new(">= 1.0")`                             | `VersionRequirement.parse(">= 1.0")`                      |

### Conditions

| Ruby                                    | Python                          |
| --------------------------------------- | ------------------------------- |
| `Condition.new(yaml, cfg_arch)`         | `parse_condition(yaml)`         |
| `cond.satisfied_by_cfg_arch?(cfg_arch)` | `arch.condition_presence(cond)` |
| `cond.always_implies?(other)`           | `cond.implies(other)`           |
| `&`, `\|`, unary `-`                    | `&`, `\|`, `~`                  |
| `cond.to_h`                             | `cond.to_data()`                |

### IDL

| Ruby                                   | Python                                |
| -------------------------------------- | ------------------------------------- |
| `Idl::Compiler.new.compile_file(path)` | `riscv_udb.idl.parse_isa(path.read_text())` |
| `compile_func_body(...)`               | `riscv_udb.idl.parse_function_body(source)` |
| `compile_expression(expr, symtab)`     | `riscv_udb.idl.parse_expression(source)`    |
| `ast.to_h`                             | `node.to_h()`                         |
| `Idl::AstNode::TypeError`              | `riscv_udb.idl.IdlTypeError`                |

### No direct replacement

- `Instruction#encoding(xlen)`, `decode_variables` and `wavedrom_desc`: read `inst["encoding"]`.
  `riscv-udb inspect encoding` decodes one encoding.
- `Csr#address`, `length(xlen)`, `CsrField#location(xlen)` and `type(xlen)`: read the YAML, for
  example `csr["address"]` and `field.data["location"]`.
- `Portfolio#to_cfg_arch` and the in-scope portfolio queries: use
  the bundled profile configuration, for example `database.configure("RVA23U64")`.
