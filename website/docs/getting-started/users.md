---
title: Install and Use UDB
sidebar_position: 1
---

# Install and Use UDB

This guide covers how to query the database and generate artifacts. You do not need a checkout
of the repository. The package includes the database.

## Install

You only need [uv](https://docs.astral.sh/uv/). The distribution name is `riscv-udb`. The
command and the Python import name are `udb`.

```bash
# Run udb one time
uvx --from riscv-udb udb --help

# Or install the udb command
uv tool install riscv-udb
```

## Query the database

<div className="command-table">

| Command | Output | Configuration |
| --- | --- | --- |
| `udb list KIND` | The names of all records of one kind | Not used |
| `udb show KIND NAME` | One complete record, as YAML or JSON | Not used |
| `udb inspect ...` | A report for a configured architecture: what is possible or mandatory, parameter values, encoding decode | `-c`, default `_` |

</div>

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
udb generate encoding --format c -o encoding.h
udb generate instruction-table
udb generate config-header -c my-full-config.yaml -o config.h   # needs a full configuration
```

See [Generators](/docs/use/generators) for all generators.

## Use a configuration

Most commands take a configuration with `-c`. A configuration selects the extensions and
parameter values of an implementation. The package includes `_` (unconfigured), `rv32`,
`rv64`, and a configuration for each profile, for example `RVA23U64`. You can also give the path
of your own configuration file. See [Configurations](/docs/use/configurations).

To check your configuration file:

```bash
udb validate cfg -c my-config.yaml                    # check that the configuration is valid
udb validate cfg -c my-config.yaml --strict-partial   # also require every choice to be fixed
```

## Use UDB from Python

See the [Python API](/docs/use/python-api).
