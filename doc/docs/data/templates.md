---
title: Data File Templates
sidebar_position: 2
---

# Data File Templates

This page gives templates for new data files. The [Schema Reference](/docs/schemas) gives all
the fields. The [IDL documentation](/docs/idl/overview) gives the IDL syntax.

## File structure

All data files start with the same header:

```yaml
# Copyright (c) Your Name or Organization
# SPDX-License-Identifier: BSD-3-Clause-Clear

# yaml-language-server: $schema=<relative-path-to-schema>

$schema: "<schema-name>.json#"
kind: <object-type>
name: <unique-name>
```

The `yaml-language-server` comment lets editors check the file against its schema.

## Extensions

Extensions are in `spec/std/isa/ext/`. Custom extensions are in `spec/custom/isa/<name>/ext/`.

```yaml
# Copyright (c) Your Name or Organization
# SPDX-License-Identifier: BSD-3-Clause-Clear

# yaml-language-server: $schema=../../../schemas/ext_schema.json

$schema: "ext_schema.json#"
kind: extension
name: Zexample
long_name: Example Extension
description: |
  Brief description of what this extension provides.

  The description can have more than one paragraph and can use AsciiDoc markup.
type: unprivileged # or: privileged
versions:
  - version: "1.0.0"
    state: ratified # or: development, frozen, public-review, ratification-ready, nonstandard-released
    ratification_date: 2024-01
    url: https://example.com/spec # optional: link to the specification
```

The extension `type` is one of these values:

- `unprivileged`: the extension adds instructions or behavior that U-mode can use (for example,
  Zba and Zbb).
- `privileged`: the extension adds S-mode or M-mode functions (for example, Smepmp).

## Instructions

Instructions are in `spec/std/isa/inst/<Extension>/`.

```yaml
# Copyright (c) Your Name or Organization
# SPDX-License-Identifier: BSD-3-Clause-Clear

# yaml-language-server: $schema=../../../../schemas/inst_schema.json

$schema: "inst_schema.json#"
kind: instruction
name: example
long_name: Example Instruction
description: |
  Detailed description of what the instruction does.
definedBy:
  extension:
    name: I # extension that defines this instruction
assembly: xd, xs1, imm # assembly syntax with operands
encoding:
  match: "-----------------000-----0010011" # bit pattern (- = any value)
  variables:
    - name: imm
      location: 31-20 # bit positions
      sign_extend: true # optional: sign-extend this field
    - name: xs1
      location: 19-15
    - name: xd
      location: 11-7
access:
  s: always # S-mode access
  u: always # U-mode access
  vs: always # VS-mode access
  vu: always # VU-mode access
data_independent_timing: true # execution time does not depend on the data
operation(): X[xd] = X[xs1] + $signed(imm);
```

The `access` values are `always`, `sometimes`, or `never`. If a value is `sometimes`, also give
`access_detail`.

### Encoding variables

These are the common variable properties:

- `location`: the bit range, for example `31-20`, `19-15`, or `31|7|30-25|11-8` for a field
  that is not contiguous.
- `sign_extend`: set to `true` for signed immediates.
- `left_shift`: shift the value left by N bits. Branch offsets use this property.

### Pseudoinstructions

An instruction can give its pseudoinstructions:

```yaml
pseudoinstructions:
  - when: (xd == 0 && xs1 == 0 && imm == 0)
    to: nop
  - when: imm == 0
    to: mv xd, xs1
```

### Operation IDL

The `operation()` field contains IDL code. These are common patterns:

```yaml
# Simple arithmetic
operation(): X[xd] = X[xs1] + $signed(imm);

# More than one line
operation(): |
  XReg result = X[xs1] + X[xs2];
  if (result == 0) {
    # handle the zero case
  }
  X[xd] = result;

# Branch instruction
operation(): |
  if (X[xs1] == X[xs2]) {
    jump_halfword($pc + $signed(imm));
  }
```

## CSRs

CSRs are in `spec/std/isa/csr/` or in a subdirectory for the extension.

```yaml
# Copyright (c) Your Name or Organization
# SPDX-License-Identifier: BSD-3-Clause-Clear

# yaml-language-server: $schema=../../../schemas/csr_schema.json

$schema: "csr_schema.json#"
kind: csr
name: mexample
long_name: Machine Example CSR
address: 0x350 # CSR address
writable: true # false for read-only CSRs
priv_mode: M # M, S, U, VS, or D
length: MXLEN # or: 32, 64, SXLEN, VSXLEN, XLEN
description: |
  Description of what this CSR controls.
definedBy:
  extension:
    name: Sm
fields:
  FIELD_NAME:
    location: 7-4 # bit range
    description: |
      Description of this field.
    type: RW # field type (see below)
    reset_value: 0
```

### CSR field types

The field types do not always agree with the WARL and WLRL types in the RISC-V specifications.
The RISC-V types are not always clear or consistent.

| Type    | Meaning                                                                    |
| ------- | -------------------------------------------------------------------------- |
| `RO`    | Read-only                                                                  |
| `RO-H`  | Read-only, and hardware updates the field                                  |
| `RW`    | Read-write                                                                 |
| `RW-R`  | Read-write, but only some values are legal. `sw_write()` is necessary.     |
| `RW-H`  | Read-write, and hardware updates the field                                 |
| `RW-RH` | Read-write, only some values are legal, and hardware updates the field     |

### Different locations for RV32 and RV64

If a field location is different in RV32 and RV64, use `location_rv32` and `location_rv64`:

```yaml
fields:
  BASE:
    location_rv64: 63-2
    location_rv32: 31-2
    description: Base address field.
    type: RW
    reset_value: 0
```

### Field types that change with the configuration

Use `type()` when the field type depends on the configuration. This example is from `mtvec`:

```yaml
fields:
  MODE:
    location: 1-0
    description: Vectoring mode for asynchronous interrupts.
    type(): |
      if (MTVEC_ACCESS == "ro") {
        return CsrFieldType::RO;
      }

      return ($array_size(MTVEC_MODES) == 1) ? CsrFieldType::RO : CsrFieldType::RWR;
```

Use `reset_value()` when the reset value depends on the configuration.

### Software write behavior

Use `sw_write(csr_value)` to give the value that a software write puts in the field:

```yaml
fields:
  VALUE:
    location: 31-0
    description: Counter value.
    type: RW-R
    sw_write(csr_value): |
      if (csr_value.VALUE > MAX_VALUE) {
        return MAX_VALUE;
      }
      return csr_value.VALUE;
    reset_value: 0
```

### Field aliases

Use `alias` when a field is an alias of a field in a different CSR:

```yaml
fields:
  COUNT:
    location: 63-0
    alias: minstret.COUNT # this field is an alias of minstret.COUNT
    description: Alias of `minstret.COUNT`.
    type: RO-H
    reset_value: 0
```

## Parameters

Parameters are in `spec/std/isa/param/`.

```yaml
# Copyright (c) Your Name or Organization
# SPDX-License-Identifier: BSD-3-Clause-Clear

# yaml-language-server: $schema=../../../schemas/param_schema.json

$schema: param_schema.json#
kind: parameter
name: EXAMPLE_PARAM
long_name: Example Parameter
description: |
  Description of what this parameter controls.
schema:
  type: integer
  minimum: 0
  maximum: 64
definedBy:
  extension:
    name: Zexample
```

The `schema` key is a JSON Schema for the parameter value:

```yaml
# Integer parameter
schema:
  type: integer
  minimum: 1
  maximum: 128

# Boolean parameter
schema:
  type: boolean

# Enum parameter
schema:
  type: string
  enum:
    - "option1"
    - "option2"
    - "option3"

# Array parameter
schema:
  type: array
  items:
    type: integer
```

## Register files

Register files are in `spec/std/isa/register_file/`. This example is part of `X.yaml`:

```yaml
$schema: register_file_schema.json#
kind: register_file
name: X
long_name: General Purpose Registers
description: |
  The 'X' register file contains the general-purpose integer registers.
definedBy: I
register_class: general_purpose
register_length(): return MXLEN; # all registers in the file have the same width
registers:
  - name: x0 # the position in the list gives the register index
    abi_mnemonics: [zero]
    roles: [zero]
    reset_value: "0"
    description: |
      Register x0 is hardwired with all bits equal to 0.
    arch_read(): | # behavior that the architecture requires
      return 0;
    arch_write(value): |
      return 0;
  - name: x1
    abi_mnemonics: [ra]
    caller_saved: true
    roles: [return_address]
    description: Return address register used by CALL/JAL instructions.
```

## Validation

To check your changes, see [Validate data](./index.md#validate-data). These are common errors:

1. **A required field is missing.** Look in the schema for the required properties.
2. **A field has the wrong type.** Make sure that each value has the correct type (string,
   integer, and so on).
3. **A location has the wrong format.** Use the `N-M` format for bit ranges.
4. **An extension reference is not correct.** Make sure that the extension exists.

## Recommendations

1. Give a `long_name` that people can read easily.
2. Write clear descriptions. Use AsciiDoc markup for complex descriptions.
3. Look at similar files and use the same patterns.
4. Validate your changes before you open a pull request.

## Examples in the repository

For complete examples, see these files:

- Extensions: `spec/std/isa/ext/Zicbom.yaml`, `spec/std/isa/ext/Zba.yaml`
- Instructions: `spec/std/isa/inst/I/addi.yaml`, `spec/std/isa/inst/Zalrsc/lr.w.yaml`
- CSRs: `spec/std/isa/csr/mtvec.yaml`, `spec/std/isa/csr/mstatus.yaml`
- Parameters: `spec/std/isa/param/CACHE_BLOCK_SIZE.yaml`
- Register files: `spec/std/isa/register_file/X.yaml`
