---
title: Get the Data
sidebar_position: 2
---

# Get the Data

This site publishes the UDB data from the `main` branch. You can use it without the `riscv-udb` tool.

## Resolved database

The resolved database has one YAML file for each record. Each file is the complete record after
UDB resolves inheritance (`$inherits`) and the other database operators.

- [Browse the index](https://riscv.github.io/riscv-unified-db/resolved_spec/index.yaml): the list of all files.
- Browse one record, for example the [Sm extension](https://riscv.github.io/riscv-unified-db/resolved_spec/ext/Sm.yaml).

To download all files, get the resolved database archive from a
[release](https://github.com/riscv/riscv-unified-db/releases).

To make the resolved database yourself, for example with an overlay:

```bash
riscv-udb --overlay my-overlay generate resolved-database -o resolved
```

## JSON schemas

The schemas are in `spec/schemas/` and in the `riscv-udb` package. Each UDB release includes
the schemas that match its data. The [Schema Reference](/docs/schemas) shows each schema.

## License information

The [REUSE bill of materials](https://riscv.github.io/riscv-unified-db/reuse_bom.txt) gives the copyright and license of each
file in the repository.
