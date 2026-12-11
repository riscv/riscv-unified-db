---
title: Overlays
sidebar_position: 3
---

# Overlays

An overlay is a directory of YAML files that changes the standard data. Use an overlay to add a
custom extension, instruction, or CSR, or to change a standard record. The standard files do not
change.

## Make an overlay

An overlay uses the same relative paths as the standard data in `spec/std/isa` (see
[Directory layout](/docs/data#directory-layout)). A file at the
same path as a standard file changes that record. A file at a new path adds a record.

```text
my_overlay/
  ext/Xcustom.yaml      # a new extension
  csr/marchid.yaml      # changes the standard marchid CSR
```

A new record is a complete file, with `$schema`, `kind`, and `name`:

```yaml
$schema: "ext_schema.json#"
kind: extension
name: Xcustom
long_name: A new custom extension
type: unprivileged
versions:
  - version: "0.1.0"
    ratification_date: unknown
    state: development
description: |
  A new custom extension.
```

A change to a standard record contains only the keys that change:

```yaml
fields:
  Architecture:
    description: Custom overlay description
```

UDB merges an overlay file on top of the standard file with
[JSON Merge Patch (RFC 7386)](https://datatracker.ietf.org/doc/html/rfc7386). Maps merge. Lists
and values replace the standard value. `null` removes a key.

The repository has complete examples in `spec/custom/isa`.

## Use an overlay

Give the overlay directory with `--overlay`, before the command name:

```bash
riscv-udb --overlay my_overlay list extensions
riscv-udb --overlay my_overlay show csr marchid
riscv-udb --overlay my_overlay inspect extensions -c my-config.yaml
```

To use more than one overlay, repeat `--overlay`. The overlays apply in the order that you give
them.

In Python, give the overlay directories to the database:

```python
from riscv_udb import Database

database = Database.bundled(overlays=["my_overlay"])
```

## Overlays and configurations

A configuration can declare the overlay that it needs with `arch_overlay`:

```yaml
arch_overlay: my_overlay
```

`riscv-udb` does not load the overlay from this name. You must still give `--overlay`, and the last
part of the directory name must be the same as `arch_overlay`. If you do not give it, `riscv-udb`
stops with an error.

## Check an overlay

```bash
riscv-udb --overlay my_overlay validate cfg -c my-config.yaml
riscv-udb --overlay my_overlay generate resolved-database -o resolved
```

`generate resolved-database` writes each record after UDB applies the overlay. Use it to see the
result of your changes.
