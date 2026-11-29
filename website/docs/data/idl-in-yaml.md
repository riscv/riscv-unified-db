---
title: IDL in YAML
sidebar_position: 6
---

# YAML Styles for IDL Fields

A YAML field that contains IDL code has a key that ends in `()`. Examples are `operation()`,
`sw_read()`, and the `idl()` key of a condition. These fields must use one of two YAML scalar
styles:

- **Plain style**, for an IDL expression on one line.
- **Literal block style** (`|`), for IDL code on more than one line.

An empty value can use any style.

## Valid examples

```yaml
# Plain style: IDL on one line
sw_read(): return 5;

# Literal block style: IDL on more than one line
sw_read(): |
  if (x > 0) {
    return 3;
  }
  return 4;

# Condition with IDL
requirements:
  idl(): -> MXLEN == 32;

# Condition on more than one line
requirements:
  idl(): |
    for (U32 i = 3; i < 32; i++) {
      HPM_COUNTER_EN[i] -> HCOUNTENABLE_EN[i];
    }
```

## Examples that are not valid

```yaml
# Folded style: not allowed
sw_read(): >
  return 5;

# Single-quoted style: not allowed
sw_read(): 'return 5;'

# Double-quoted style: not allowed
sw_read(): "return 5;\n"
```

## Why

This rule has two benefits:

1. **Correct source locations.** Tools can find the line, column, and byte offset of the IDL
   code in the YAML file. With folded and quoted styles, the source locations are not clear. It
   is then difficult to show the exact location of an error.
2. **Uniform style.** The data files have one consistent style. This makes them easier to review
   and maintain.
