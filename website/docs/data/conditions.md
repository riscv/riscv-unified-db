---
title: Conditions
sidebar_position: 4
---

# Conditions

Much UDB data applies only under a condition. For example:

- The `Zfinx` extension is allowed only if the `F` extension is not implemented.
- The `C` extension requires `Zcf` only if `F` is implemented and XLEN is 32.
- The `MTVEC_BASE_ALIGNMENT_DIRECT` parameter applies only when `MTVEC_MODES` includes direct
  mode.

All conditions use the same subschema, in all places where they occur. Keys such as
`definedBy` and `requirements` take a condition.

You can write a condition in two forms:

- a [YAML condition](#terms), or
- an [IDL condition](#idl-conditions), which uses a subset of [IDL](/docs/idl/overview).

The two forms are equivalent. You can also mix them: a YAML logic tree can contain IDL
conditions as leaves. Use the form that is easiest to read and write.

## Examples

These examples are from the database.

The `mstatus` CSR is defined when any version of the `Sm` extension is implemented:

```yaml
# mstatus.yaml
definedBy:
  extension:
    name: Sm
```

`C` requires `Zca`. With `F` and XLEN 32, it requires `Zcf`. With `D`, it requires `Zcd`:

```yaml
# C.yaml
requirements:
  allOf:
    - extension:
        name: Zca
    - anyOf:
        - not:
            extension:
              name: F
        - xlen: 64
        - extension:
            name: Zcf
    - oneOf:
        - not:
            extension:
              name: D
        - extension:
            name: Zcd
```

A condition in IDL. If `Shcounterenw` is implemented, the condition must be true. If it is
false, the configuration is not valid:

```yaml
# Shcounterenw.yaml
requirements:
  idl(): |
    -> implemented?(ExtensionName::H);

    for (U32 i = 3; i < 32; i++){
      HPM_COUNTER_EN[i] -> HCOUNTENABLE_EN[i];
    }
  reason:
    Shcounterenw requires that all non-read-only-0 counters can enabled with hcounteren.
```

## Terms

A YAML condition has three types of terms:

- An **extension requirement**, for example extension `Sm`, version `>= 1.12`.
- A **parameter requirement**, for example `MXLEN` equals `32`.
- An **XLEN requirement**, for example `xlen: 32`. `xlen` is the XLEN of the current mode at run
  time. It can be different from `MXLEN`.

A condition can also be the constant `true` or `false`.

Use [boolean operators](#boolean-operators) to combine terms into complex conditions.

### Extension requirements

The key `extension` starts an extension requirement. It takes an extension `name` and an
optional `version`. If there is no `version`, all versions match (`>= 0`).

The `version` is one or more version requirements. These are the operators:

| Operator | Meaning               | Example  |
| -------- | --------------------- | -------- |
| `=`      | Equal to              | `= 1.0`  |
| `!=`     | Not equal to          | `!= 1.0` |
| `>`      | Greater than          | `> 1.0`  |
| `<`      | Less than             | `< 1.0`  |
| `>=`     | Greater than or equal | `>= 1.0` |
| `<=`     | Less than or equal    | `<= 1.0` |
| `~>`     | Compatible with       | `~> 1.0` |

A version without an operator means `=`.

If there is only one requirement, `version` can be a string instead of a list. These two
requirements are equivalent:

```yaml
extension:
  name: A
  version: ">= 1.0"
```

```yaml
extension:
  name: A
  version:
    - ">= 1.0"
```

RISC-V does not use semantic versioning. Thus, `2.0` can be compatible with `1.0`. This is true
if no version after `1.0`, up to and including `2.0`, is marked as breaking. See
[Versions](./versioning.md).

More examples:

```yaml
# require C, any version
extension:
  name: C
```

```yaml
# require D, version 1.0.0 exactly
extension:
  name: D
  version: = 1.0
```

```yaml
# require D, a version compatible with 1.0.0
extension:
  name: D
  version: ~> 1.0
```

```yaml
# require D, version 1.0.0 or later, but earlier than 2.0.0
extension:
  name: D
  version: [">= 1.0", "< 2.0"]
```

In an extension requirement, you can use `allOf`, `anyOf`, `oneOf`, `noneOf`, and `not` to
combine extensions. Each item is an extension requirement without the `extension` key:

```yaml
extension:
  allOf:
    - name: C
    - name: D
```

### Parameter requirements

The key `param` starts a parameter requirement. It takes a parameter `name` and one test. It
can also take a `reason`.

When the parameter is a scalar, use one of these tests:

| Key                  | Meaning                                           | Example                 |
| -------------------- | ------------------------------------------------- | ----------------------- |
| `equal`              | The value is equal to                             | `equal: 5`              |
| `notEqual`           | The value is not equal to                         | `notEqual: "a string"`  |
| `lessThan`           | The value is less than                            | `lessThan: 5`           |
| `greaterThan`        | The value is greater than                         | `greaterThan: 5`        |
| `lessThanOrEqual`    | The value is less than or equal to                | `lessThanOrEqual: 5`    |
| `greaterThanOrEqual` | The value is greater than or equal to             | `greaterThanOrEqual: 5` |
| `oneOf`              | The value is equal to one of the items in a list  | `oneOf: [5, 7]`         |

`equal` and `notEqual` accept integers, strings, and booleans.

When the parameter is an array, the test can examine one element, look for a value, or compare
the size of the array:

| Key        | Meaning                                                              | Example                    |
| ---------- | -------------------------------------------------------------------- | -------------------------- |
| `index`    | Compare the element at this index. Use it with a scalar test.        | `index: 1` and `equal: 5`  |
| `includes` | The array includes the value                                         | `includes: 5`              |
| `size`     | Compare the size of the array. Use it with a scalar test.            | `size: true` and `equal: 2` |

Examples:

```yaml
param:
  name: MXLEN
  equal: 32
  reason: Extension is only defined in RV32
```

```yaml
param:
  name: PHYS_ADDR_WIDTH
  greaterThanOrEqual: 34
```

```yaml
param:
  name: NUM_PMP_ENTRIES
  oneOf: [16, 64]
```

```yaml
param:
  name: MTVEC_MODES
  includes: 0
  reason: Only relevant when direct mode is supported
```

Like extension requirements, a parameter requirement can use `allOf`, `anyOf`, `oneOf`,
`noneOf`, and `not` to combine tests on parameters.

## Boolean operators

The boolean operators are similar to the operators in
[JSON Schema](https://json-schema.org). Use them at the top level of a condition to combine
terms of any type. Use them in an `extension` or `param` term to combine terms of that type.

| Operator     | Meaning                                              |
| ------------ | ---------------------------------------------------- |
| `allOf`      | Logical AND. Give a list of two or more conditions.  |
| `anyOf`      | Logical OR. Give a list of two or more conditions.   |
| `oneOf`      | Exactly one is true. Give a list of two or more conditions. |
| `noneOf`     | Logical NOR. Give a list of two or more conditions.  |
| `not`        | Logical NOT. Give one condition.                     |
| `if`, `then` | Implication. True unless `if` is true and `then` is false. |

`if` and `then` are allowed only at the top level. Each one takes a full condition:

```yaml
# MTVEC_BASE_ALIGNMENT_VECTORED.yaml
requirements:
  if:
    param:
      name: MXLEN
      equal: 32
  then:
    param:
      name: MTVEC_BASE_ALIGNMENT_VECTORED
      lessThanOrEqual: 0x80000000
```

More examples:

```yaml
# require the C and D extensions
extension:
  allOf:
    - name: C
    - name: D
```

```yaml
# require the C extension and MXLEN == 32
allOf:
  - extension:
      name: C
  - param:
      name: MXLEN
      equal: 32
      reason: Only applies with RV32
```

```yaml
# require Zcf version 1.0.0 if F is implemented
if:
  extension:
    name: F
    version: ~> 2.2
then:
  extension:
    name: Zcf
    version: = 1.0.0
```

## IDL conditions

An IDL condition uses the key `idl()`. It can also have a `reason`. It cannot have other keys.

The body contains one or more implications (`A -> B`). An implication without a left side
(`-> B`) means that `B` must be true. All implications must be true.

These IDL conditions are equivalent to the [extension requirements](#extension-requirements)
for `A` above:

```yaml
idl(): -> implemented?(ExtensionName::A);
```

```yaml
idl(): -> implemented_version?(ExtensionName::A, ">= 1.0");
```

All parameters are in scope. Thus, these conditions are equivalent to the parameter
requirements above:

```yaml
idl(): -> MXLEN == 32;
reason: Extension is only defined in RV32
```

```yaml
idl(): -> $array_includes?(MTVEC_MODES, 0);
reason: Only relevant when direct mode is supported
```

### IDL subset for conditions

A condition can use only a subset of IDL.

**Variables.** All parameters are in scope. Other globals, such as `current_mode`, are not in
scope. This is true also for constant globals.

**Statements.** These are the only statements that are allowed:

- implications
- `for` loops

`if`/`else` statements are not allowed. Use implications.

**Expressions.** Expressions can compare a parameter to a value that is known at compile time.
They can use `&&`, `||`, and `!`. User-defined functions are not allowed. Only these built-in
functions are allowed:

- `implemented?(ExtensionName::A)`: true if the configuration implements `A`, or if an
  implemented extension implies `A`.
- `implemented_version?(ExtensionName::A, ">= 1.0")`: true if the configuration implements a
  version of `A` that satisfies the requirement, or if an implemented extension implies that
  version.
- `xlen()`: the XLEN of the current mode at run time. Compare it only with `==` or `!=`, and
  only with 32 or 64.
- `$array_includes?(ARRAY_PARAM, 1)`: true if `ARRAY_PARAM` includes the value 1.
- `$array_size(ARRAY_PARAM)`: the number of elements in `ARRAY_PARAM`.
