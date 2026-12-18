---
title: Data Format
sidebar_position: 2
---

# Data Format

UDB data is in [YAML](https://en.wikipedia.org/wiki/YAML) files. A
[JSON Schema](https://json-schema.org/) for each kind of file checks the structure of the data.
The schemas are in `spec/schemas/`. The [Schema Reference](/docs/schemas) shows each schema.

## Why UDB uses structured data

RISC-V is a configurable standard. Hundreds of optional extensions and many unnamed
implementation options change the behavior of the architecture. Implementations can also add
custom extensions. Thus, two valid implementations can have very different specifications.

UDB uses this approach:

- The standard data in `spec/std/isa/` covers all implementation options. Most data is
  structured YAML. Complex behavior, such as an instruction operation, is in
  [IDL](/docs/idl/overview).
- A [configuration](/docs/use/configurations) in `cfgs/` gives the parameter values
  and the extensions of an implementation.
- The `riscv-udb` tools apply a configuration to the data. They remove the behavior that does not apply
  and merge the behavior that more than one extension changes.

## Directory layout

The standard data is in `spec/std/isa/`. Each record has its own file.

| Directory                                       | Contents                                        |
| ----------------------------------------------- | ----------------------------------------------- |
| `ext/`                                          | Extensions                                      |
| `inst/<Extension>/`                             | Instructions                                    |
| `csr/`                                          | Control and status registers (CSRs)             |
| `param/`                                        | Parameters                                      |
| `register_file/`                                | Register files (`X`, `F`, `V`)                  |
| `exception_code/`, `interrupt_code/`            | Exception and interrupt codes                   |
| `inst_opcode/`, `inst_type/`, `inst_subtype/`   | Instruction formats                             |
| `inst_var/`, `inst_var_type/`                   | Instruction encoding variables                  |
| `profile/`, `profile_release/`, `profile_family/` | Profiles                                      |
| `isa/`                                          | Shared IDL functions and globals                |
| `prose/`                                        | Shared description text                         |

Custom extensions are in `spec/custom/isa/`. See [Overlays](/docs/use/overlays).

## File header

Each data file starts with these keys:

```yaml
$schema: "<schema-name>.json#"
kind: <object-type>
name: <unique-name>
```

## Generated files

Some data files are generated from `.layout` templates. Examples are the AMO variants, the
hardware performance counters, and the PMP registers. A generated file has a header that names
its template. Do not edit a generated file. Edit the template, then run `mise run gen`.

## Overlays and resolution

An overlay is a directory of YAML files that changes the standard data. Use overlays to add
custom extensions or to change standard records. Give overlays to the `riscv-udb` command with
`--overlay <path>`. See [Overlays](/docs/use/overlays).

UDB resolves the data in two steps:

1. It merges the overlay files on top of the standard files with
   [JSON Merge Patch (RFC 7386)](https://datatracker.ietf.org/doc/html/rfc7386).
2. It applies the database operators. `$inherits` copies data from another record.
   `$remove` removes list items from the inherited data.

`uv run riscv-udb show <kind> <name>` prints the resolved record. Use
`uv run riscv-udb generate resolved-database -o <dir>` to write the resolved database.

## Validate data

```bash
uv run riscv-udb validate data   # resolve and schema-check all records
mise run check:data        # the same check as a mise task
mise run check             # all lint and data checks
```

The pre-commit hooks also check changed files against their schemas.

## More information

- [Representing a new extension](./adding-extension.md): the records, behavior, and verification
  needed for a complete extension contribution
- [Data file templates](./templates.md): templates for extensions, instructions, CSRs, and
  parameters
- [Conditions](./conditions.md): how to write conditions such as `definedBy` and `requirements`
- [Versions](./versioning.md): version strings and compatibility
- [Descriptions](./prose.md): how to write description text
- [IDL in YAML](./idl-in-yaml.md): YAML styles for IDL fields
- [Schema versions](./schema-versions.md): how schemas are versioned and published
