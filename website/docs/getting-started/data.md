---
title: Get the Data
sidebar_position: 2
---

# Get the Data

This site publishes the UDB data from the `main` branch. You can use it without the `udb` tool.

## Resolved database

The resolved database has one YAML file for each record. Each file is the complete record after
UDB resolves inheritance (`$inherits`) and the other database operators.

- [Browse the index](https://riscv.github.io/riscv-unified-db/resolved_spec/index.yaml): the list of all files.
- Browse one record, for example the [Sm extension](https://riscv.github.io/riscv-unified-db/resolved_spec/ext/Sm.yaml).
- [Download all files](https://riscv.github.io/riscv-unified-db/resolved_spec/resolved_spec.tar.gz) as a `.tar.gz` archive.

Each [release](https://github.com/riscv/riscv-unified-db/releases) also has an archive of the
resolved database for that version.

To make the resolved database yourself, for example with an overlay:

```bash
udb --overlay my-overlay generate resolved-database -o resolved
```

## JSON schemas

Each published schema version has a permanent URL:
`https://riscv.github.io/riscv-unified-db/schemas/<schema_name>/<version>/<schema_name>`.

- [List of published versions](https://riscv.github.io/riscv-unified-db/schemas/index.json)
- [Schema Reference](/docs/schemas): the current version of each schema
- [Schema Versions](/docs/data/schema-versions): how schemas get versions and releases

## License information

The [REUSE bill of materials](https://riscv.github.io/riscv-unified-db/reuse_bom.txt) gives the copyright and license of each
file in the repository.
