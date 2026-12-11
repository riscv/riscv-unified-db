---
title: Versions
sidebar_position: 5
---

# Versions

All extension releases, profile releases, and similar objects in UDB **must** have a version.
This page tells how UDB writes and orders versions.

## Version format

A version has three parts: MAJOR, MINOR, and PATCH. It can also have a `-pre` suffix to show a
pre-release. MAJOR is always necessary. If MINOR or PATCH is not given, its value is zero.

The format is similar to [Semantic Versioning](https://semver.org/). But **UDB versions are not
semantic**, because RISC-V International does not use semantic versioning.

Valid version strings:

```text
# Three ways to write version 1.0.0
1
1.0
1.0.0

2.1

1.0.1-pre
```

A version that is not valid:

```text
# With -pre, MAJOR, MINOR, and PATCH are all necessary
1.0-pre
```

A `-pre` version comes immediately before the release with the same numbers. For example,
`1.0.1-pre` comes before `1.0.1`.

## Version compatibility

A version is compatible with an earlier version, unless a breaking version comes between them.
For example, version 1.0.1 is compatible with version 1.0.0 if 1.0.1 is not breaking. Version
2.0 is **never** compatible with version 2.1. Version 2.1 is compatible with version 2.0 if 2.1
is not breaking.

The `~>` operator in a [version requirement](./conditions.md#extension-requirements) uses this
rule.

### Breaking versions

A breaking version must have an explicit mark, because RISC-V International does not use
semantic versioning.

A breaking version is not compatible with any earlier version. The mark is in the YAML
definition of the version:

```yaml
versions:
  - version: "1.0"
    # ...
  - version: "1.1"
    breaking: true # 1.1 is not compatible with any version before 1.1
    # ...
```
