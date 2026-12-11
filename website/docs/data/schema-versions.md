---
title: Schema Versions
sidebar_position: 8
---

# Schema Versions

The JSON schemas in `spec/schemas/` check the UDB data files. Each schema has its own version.
Thus, a data file can record the schema version that it agrees with, and earlier versions stay
available when the schemas change.

## Directory layout

```text
spec/schemas/
├── README.md                    # short pointer to this page
├── json-schema-draft-07.json    # copy of the JSON Schema Draft-07 meta-schema (not versioned)
└── <schema>.json                # schema files (current version)
```

All `.json` files, except `json-schema-draft-07.json`, are the current versions of the schemas.

## Schema identification (`$id`)

Each schema file has a top-level `$id` key. Its value is the version string, for example `v0.1`:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "v0.1",
  ...
}
```

The [Schema Reference](/docs/schemas) shows the current version of each schema.

Source data files refer to a schema by its file name, for example `csr_schema.json#`. In
resolved data, UDB adds the version to `$schema`, for example `v0.3/csr_schema.json#`. Thus, the
resolved file records the exact schema version.

When UDB publishes a schema, it expands `$id` to the full URL:
`https://riscv.github.io/riscv-unified-db/schemas/<schema_name>/<version>/<schema_name>`.

## `json-schema-draft-07.json`

This file is an exact copy of the
[JSON Schema Draft-07 meta-schema](https://json-schema.org/draft-07/schema). It does not have a
UDB version. Its `$id` comes from the JSON Schema specification
(`http://json-schema.org/draft-07/schema#`). Do not change this file.

## When to release a new version

A schema change needs a new version. This includes changes that add properties and changes that
break data.

A new version is not necessary if the change is only to metadata, such as descriptions or
examples.

## Release a new schema version

1. Change the `$id` of the changed schema to the new version, for example `v0.2`. Schemas that
   did not change keep their `$id`.
2. Run `mise run gen`. This regenerates the [Schema Reference](/docs/schemas) pages.
3. Optional: run `uv run riscv-udb dev schema-bundle -o gen/schemas` to write the resolved
   schemas to `gen/schemas/<schema_name>/<version>/`. Run `mise run check:schema-versions` to
   compare them with the published versions. This check needs network access.
4. Merge the change to `main`. The **Schema Release** workflow
   (`.github/workflows/schema-release.yml`) then publishes each new version as a GitHub release
   with the tag `schemas/<schema_name>/<version>`.

Published versions do not change. If a release already exists with different content, the
workflow fails. Change the schema `$id` to a new version. Do not overwrite a published version.

Earlier versions stay available from their GitHub release tags and at
`https://riscv.github.io/riscv-unified-db/schemas/<schema_name>/<version>/<schema_name>`.
