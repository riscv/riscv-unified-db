---
title: For Users
sidebar_position: 1
---

# Getting Started for Users

This guide covers how to query the database and generate artifacts. You do not need a checkout
of the repository. The package includes the database.

## Install

You only need [uv](https://docs.astral.sh/uv/). The distribution name is `riscv-udb`. The
command and the Python import name are `udb`. Until the first release on PyPI, install from
GitHub:

```bash
# Run udb one time
uvx --from git+https://github.com/riscv/riscv-unified-db udb --help

# Or install the udb command
uv tool install git+https://github.com/riscv/riscv-unified-db
```

## Query the database

| Command | Output | Configuration |
| --- | --- | --- |
| `udb list KIND` | The names of all records of one kind | Not used |
| `udb show KIND NAME` | One complete record, as YAML or JSON | Not used |
| `udb inspect ...` | A report for a configured architecture: what is possible or mandatory, parameter values, encoding decode | `-c`, default `_` |

`list` and `show` give the same output for all configurations. Use `inspect` for questions
about one configuration.

```bash
udb list extension                          # list all extensions
udb show instruction add                    # show one record as YAML
udb show extension Zba -f json              # show one record as JSON
udb inspect extension I -c rv64             # report on an extension in a configuration
udb inspect encoding fff10093 --width 32    # decode an instruction encoding
```

Run `udb --help` at any command level to see the options.

## Generate artifacts

```bash
udb generate config-header -c rv64 -o config.h
udb generate instruction-table
```

See [Generators](/docs/tools/generators) for all generators.

## Use a configuration

Most commands take a configuration with `-c`. A configuration selects the extensions and
parameter values of an implementation. The standard configurations are `_` (unconfigured),
`rv32`, and `rv64`. You can also give the path of your own configuration file. See
[Configurations](/docs/concepts/configurations/overview).

To check your configuration file:

```bash
udb validate cfg -c my-config.yaml                    # check that the configuration is valid
udb validate cfg -c my-config.yaml --strict-partial   # also require every choice to be fixed
```

## Use UDB from Python

See the [Python API](/docs/tools/python-api).
