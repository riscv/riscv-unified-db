---
title: Descriptions
sidebar_position: 5
---

# Descriptions

Many UDB records have prose in a `description` field. Write the prose as
[AsciiDoc](https://docs.asciidoctor.org/asciidoc/latest/). Use a literal block (`|`) when the
text has more than one paragraph:

```yaml
description: |
  Controls the endianness of data in VS-mode (0 = little, 1 = big).

  Instructions are always little endian, regardless of the data setting.
```

## Text that depends on the configuration

Some text applies only to some configurations. Use template tags for this text:

- `{% if ... %}`, `{% elif ... %}`, `{% else %}`, and `{% endif %}` select text.
- `{{ ... }}` inserts a value.
- `{% for row in ... %}` and `{% endfor %}` repeat text for each item of a list.
- A `-` in a tag (`{%-`, `-%}`) removes the whitespace next to the tag.

The tags can use these names:

| Name                               | Value                                                                                                       |
| ---------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| `extensions.<Name>`                | True if the configuration implements the extension                                                         |
| `extension_queries.S_gt_1_9_1`     | True if the implemented S version is greater than 1.9.1                                                    |
| `params.<NAME>`                    | The value of a parameter                                                                                    |
| `derived.has_xlen_32`              | True if any mode can have XLEN 32                                                                           |
| `derived.va_size`                  | The virtual address size: 57 with Sv57, 48 with Sv48, otherwise 39                                         |
| `derived.cache_block_size_log2`    | log2 of `CACHE_BLOCK_SIZE`                                                                                  |
| `derived.min_cache_granularity`    | The smaller of `PMP_GRANULARITY` and `PMA_GRANULARITY`                                                     |
| `exception_code_rows`              | One `! number ! name` table row for each exception code that can exist, from the `exception_code` records |
| `interrupt_code_rows`              | One `! number ! name` table row for each interrupt code that can exist, from the `interrupt_code` records |

Example from `lr.w.yaml`:

```yaml
description: |
  Loads a word from the address in xs1, places the sign-extended value in xd,
  and registers a _reservation set_ -- a set of bytes that subsumes the bytes in the
  addressed word.

  {%- if params.MXLEN == 64 -%}
  The 32-bit load result is sign-extended to 64-bits.
  {%- endif -%}
```

When a tool generates documentation for a configuration, it evaluates the tags. A parameter
that can exist in the configuration but has no value is unknown. It is an error to insert an
unknown value, or to read a parameter that cannot exist in the configuration.

## Conditional text list

The schema also lets `description` be a list of entries. Each entry has `text` and an optional
`when()` IDL expression. The text applies only when `when()` is true:

```yaml
description:
  - text: |
      Since the CPU does not support big endian in VS-mode, this is hardwired to 0.
    when(): return VS_MODE_ENDIANNESS == "little";
```

The standard data does not use this form, and the documentation generators accept only a
string. Use template tags instead.
