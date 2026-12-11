---
title: Install and Use UDB
sidebar_position: 1
---

# Install and Use UDB

This guide covers how to query the database and generate artifacts. You do not need a checkout
of the repository. The package includes the database.

## Install

You only need [uv](https://docs.astral.sh/uv/). The package and the command are
`riscv-udb`. The Python import name is `riscv_udb`.

```bash
# Run riscv-udb one time
uvx riscv-udb --help

# Or install the riscv-udb command
uv tool install riscv-udb
```

An installed package also gives `udb`, a short name for `riscv-udb`. This guide uses
`riscv-udb`. `uvx udb` does not work, because `udb` is not a package name.

## Query the database

<div className="command-table">

| Command | Output | Configuration |
| --- | --- | --- |
| `riscv-udb list KINDS` | The names of all records of one kind, for example `list csrs` | Not used |
| `riscv-udb show KIND NAME` | One complete record, as YAML or JSON | Not used |
| `riscv-udb inspect ...` | A report for a configured architecture: what is possible or mandatory, parameter values, encoding decode | `-c`, default `_` |

</div>

`list` and `show` give the same output for all configurations. Use `inspect` for questions
about one configuration.

```bash
riscv-udb list extensions                         # list all extensions
riscv-udb show instruction add                    # show one record as YAML
riscv-udb show extension Zba -f json              # show one record as JSON
riscv-udb inspect extension I -c rv64             # report on an extension in a configuration
riscv-udb inspect csr mstatus -c rv64             # report on a CSR and its fields in a configuration
riscv-udb inspect encoding fff10093 --width 32    # decode an instruction encoding
```

Run `riscv-udb --help` at any command level to see the options.

## Generate artifacts

```bash
riscv-udb generate encoding --format c -o encoding.h
riscv-udb generate instruction-table
riscv-udb generate config-header -c my-full-config.yaml -o config.h   # needs a full configuration
```

See [Generators](/docs/use/generators) for all generators.

## Use a configuration

Most commands take a configuration with `-c`. A configuration selects the extensions and
parameter values of an implementation. The package includes `_` (unconfigured), `rv32`,
`rv64`, and a configuration for each profile, for example `RVA23U64`. You can also give the path
of your own configuration file. See [Configurations](/docs/use/configurations).

To check your configuration file:

```bash
riscv-udb validate cfg -c my-config.yaml                    # check that the configuration is valid
riscv-udb validate cfg -c my-config.yaml --strict-partial   # also require every choice to be fixed
```

## Use UDB from Python

See the [Python API](/docs/use/python-api).
