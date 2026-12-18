---
title: Getting Started
sidebar_position: 1
---

# Getting Started for Spec Writers

This guide tells how to add or change specification data: extensions, instructions, CSRs, and
parameters.

For the complete set of deliverables for a new extension, see
[Representing a New Extension](./adding-extension.md).

## Set up a checkout

Development uses [mise](https://mise.jdx.dev). Install mise, then run these commands:

```bash
git clone https://github.com/riscv/riscv-unified-db.git
cd riscv-unified-db
mise run setup     # install the tools, Python dependencies, and pre-commit hooks
```

In a checkout, run the command with `uv run riscv-udb ...`.

## Change the data

1. Read [Data Format](/docs/data) to find the correct directory.
2. Copy a similar file, or start from a [template](/docs/data/templates).
3. Write the behavior in [IDL](/docs/idl/for-spec-writers). Use
   [conditions](/docs/data/conditions) for `definedBy` and `requirements`.
4. If the file is generated from a `.layout` template, edit the template. Then run
   `mise run gen`.

## Check your change

```bash
uv run riscv-udb validate data        # schema-check all records
mise run check:idl -c rv64      # type-check IDL for one configuration
mise run check                  # all lint and data checks
```

Then open a pull request. See the
[contribution guide](https://github.com/riscv/riscv-unified-db/blob/main/CONTRIBUTING.md).
