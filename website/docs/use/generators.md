---
title: Generators
sidebar_position: 4
---

# Generators

The `riscv-udb generate` command makes artifacts from the database. Generators that need a
configuration take `-c <name-or-path>`, for example `-c rv64`. The default configuration is
`_` (unconfigured). Run `riscv-udb generate <generator> --help` to see the options of a
generator. Most generators also have a Python function, `riscv_udb.generators.generate_<generator>`
(see the [Python API](./python-api.md)).

| Generator            | Output                                                                                               |
| -------------------- | ---------------------------------------------------------------------------------------------------- |
| `config-header`      | A C or SystemVerilog header with the extensions and parameter values of a full configuration         |
| `encoding`           | Instruction encodings, CSR addresses, and exception codes as C, SystemVerilog, or Go                 |
| `instruction-table`  | The complete instruction table                                                                       |
| `extension-document` | AsciiDoc for extensions, with the necessary assets, and optionally a PDF                             |
| `cpp-hart`           | C++ hart and ISS (Trusim) sources                                                                    |
| `resolved-database`  | The [resolved database](../getting-started/data.md#resolved-database), one YAML file for each record |

Examples:

```bash
riscv-udb generate encoding --format c -o encoding.h
riscv-udb generate instruction-table
```

## Configuration header

`riscv-udb generate config-header` needs a full configuration (`type: fully configured`), where each
extension and parameter has one value. The standard configurations `rv32` and `rv64` are partial,
so they do not work. See
[The Three Types of Configurations](./configurations.md#the-three-types-of-configurations). The
repository has an example in `cfgs/mc100-32-full-example.yaml`.

```bash
riscv-udb validate cfg -c my-full-config.yaml                                     # check the file first
riscv-udb generate config-header -c my-full-config.yaml -o config.h               # C
riscv-udb generate config-header -c my-full-config.yaml --format sv -o config.svh # SystemVerilog
```

The header has a `#define` (C) or `` `define `` (SystemVerilog) for each implemented extension
and each parameter value. The comment at the top of the header gives the naming rules.

## Encodings

`riscv-udb generate encoding` writes the same content in each format (`--format c`, `sv`, or `go`).

- Without `--xlen`, the output has RV32 and RV64. An instruction with a different RV32
  encoding also has an entry with the suffix `_rv32`.
- With `-e`, the output has only the instructions and CSRs whose `definedBy` names a selected
  extension, or an extension that it requires (for example, `A` requires `Zaamo` and
  `Zalrsc`).

```bash
riscv-udb generate encoding --format sv --xlen 64 -e I -e M -o decode.svh
```

## Extension PDFs

`riscv-udb generate extension-document --pdf` also writes a PDF of the document. You must install
`asciidoctor-pdf` separately. To use a different theme file, give `--pdf-theme`.

```bash
riscv-udb generate extension-document -e Zba -o build/Zba --pdf
```

## C++ ISS

`riscv-udb generate cpp-hart -c CFG -o DIR` writes the C++ sources. See
[C++ ISS (Trusim)](./cpp-iss.md) to build and run the ISS.
