---
title: Representing a New Extension
sidebar_position: 9
---

# Representing a New Extension

A complete extension contribution describes everything the extension adds or
changes: constraints/dependencies, CSRs, instructions, architectural state,
implementation-specific choices (parameters), and interactions with the
rest of the ISA.

The extension YAML file identifies just the extension metadata; separate YAML
files describe components like CSRs and instructions.

This guide is for the contributor modeling an extension in UDB. The standard
database must represent all extension-specific content and implementation
choices permitted by the specification. Once the extension is fully specified,
testers and implemetors can create device description ("configuration") files
or modify existing configurations to claim support for the new extension and
specify the implementation choices permitted by the extension.

Some fields, particularly those describing semantic functionality, are
represented in a bespoke language "IDL" (ISA Description Language). IDL is
described in the [IDL documenation](../idl).

The schemas in the `spec/schemas` directory are the authority for accepted
fields and associated values. Existing records are useful examples. Passing
schema validation (`mise run check:data`) establishes structural correctness;
it does not establish that the extension is fully modeled. It is uncommon for
new extensions to need to modify the database schema.

## Deliverables

Start with an inventory of the extension specification. For each instruction,
CSR, field, implementation option, and rule, identify the YAML record or IDL
code that will represent it.

| Content | Location under `spec/std/isa/` | When to produce it |
| --- | --- | --- |
| Extension identity and constraints | `ext/<Name>.yaml` | Always |
| Instruction syntax, encodings, and behavior | `inst/<Extension>/<mnemonic>.yaml` | For each new instruction; also update existing instructions whose behavior changes |
| CSR layout, access, and behavior | `csr/<Extension>/<name>.yaml` | For each new CSR; also update existing CSRs when adding fields or changing behavior |
| Implementation-defined choices and legal values | `param/<PARAMETER_NAME>.yaml` | For each choice that the specification leaves to implementations |
| Exception and interrupt identifiers | `exception_code/<Name>.yaml`, `interrupt_code/<Name>.yaml` | When defining new cause codes or changing their applicability |
| Shared executable semantics | `isa/*.idl`, `isa/globals.isa` | When behavior can be refactored into shared functions, types, or global state |
| Register files and register behavior | `register_file/<Name>.yaml` | When adding or changing architectural registers outside CSRs. This is rare. |
| Configuration descriptions | `cfgs/`, relevant tests | To exercise the extension, its options, and interactions |

Instruction and CSR directories organize files; their `definedBy` conditions
establish applicability. An extension record has no list of owned instructions,
CSRs, or parameters.  An extension that introduces only constraints or changes
existing behavior may need no new instruction or CSR records.

For a nonstandard extension, use an independent directory structure with the
same relative directory structure as `spec/std/isa` as a database overlay.
Supply it to commands with `--overlay`. See [Overlays](../use/overlays.md).

## Extension identity and releases

Create `spec/std/isa/ext/<Name>.yaml`, with the filename matching `name`.
The following is an example which defines the required top-level fields:

```yaml
$schema: ext_schema.json#
kind: extension
name: Zexample
long_name: Example Extension
description: |
  Describe the extension's purpose, architectural guarantees, and scope.
type: unprivileged
versions:
  - version: "0.1.0"
    state: development
```

Replace "Zexample" with the actual extension name and version.
`type` is `unprivileged` or `privileged`.
Include the repository's copyright and SPDX header and an editor schema comment
as shown in [Data File Templates](./templates.md).

Under `versions`, include a release entry for every version being modeled,
ordered from oldest to newest.
For extensions on the path to ratification, it is advised to only include the
most recent version. Upon ratification, only include the ratified
version. For the (rare) specification with multiple ratified versions, include
them all -- also ensure to carefully include the version (or range of versions)
when a component depends on the extension.

Each entry under `versions` needs `version` and `state`. The accepted states are
`development`, `frozen`, `public-review`, `ratification-ready`, `ratified`, and
`nonstandard-released`. The accuracy of pre-ratification states and versions is
not as important as for ratified extensions.

- A `ratified` release requires a non-null `ratification_date`.
- A `nonstandard-released` release requires a non-null `release_date`.
- Both dates use `YYYY-MM`, or `unknown` when the date is not recorded.
- Prefer quoted three-part versions, such as `"1.0.0"`.
  Mark ratified releases that are incompatible with prior ratified releases with
  `breaking: true`; compatibility is not inferred from a major version change.
- For unratified extensions, add the specification `url` and source
  `repositories`, when known.
  Add `company`, `doc_license`, and `rvi_jira_issue` where applicable.
- For extensions with multiple ratified versions, add a list of `changes`.
- `contributors` is nice to have, if known, but not mandatory.

Put constraints that apply to every release in the extension's `requirements`.
Put additional constraints for a particular release in that release's
`requirements`. Encode dependencies, incompatible combinations, XLEN limits,
and parameter restrictions as machine-readable conditions, rather than only in
the description. See [Versions](./versioning.md) and
[Conditions](./conditions.md).

## Applicability and interactions

Use `definedBy` on instructions, CSRs, CSR fields, parameters, and cause-code
records to state when they exist. For example, an instruction available with
version 1.0 or later of the extension and only at effective XLEN 64 would have:

```yaml
definedBy:
  allOf:
    - extension:
        name: Zexample
        version: ">= 1.0.0"
    - xlen: 64
```

Conditions can combine extension versions, parameters, and effective XLEN with
`allOf`, `anyOf`, `oneOf`, `not`, and implication (`if`/`then`). Use `anyOf`
when any of several extensions provides the same component. `oneOf` means
exactly one condition is true. A condition can also use the restricted `idl()`
condition language; see [Conditions](./conditions.md), but pure YAML is
generally preferred.

Keep three kinds of rules distinct:

- `definedBy` determines whether a component is present.
- `requirements` constrains a legal implementation of the extension or
  parameter.
- Runtime checks in IDL determine whether an operation is permitted in the
  current machine state, such as whether a controlling CSR enables access.

Review existing records affected by the extension. A new field in an existing
CSR, for example, belongs in the existing CSR record with its own
applicability condition. Instructions shared by multiple extensions retain one
record whose conditions and operation cover all defining extensions. Use a CSR
field's `affectedBy` metadata where appropriate and also represent the changed
semantics in its description and IDL.

Describe and implement effects on privilege modes, virtualization, traps,
state enable controls, dynamic extension enablement, memory behavior, and
other extensions wherever the specification defines them.

## Instructions

Create one record per new instruction mnemonic in `inst/<Extension>/`. The
required top-level fields in `inst_schema.json` are `$schema`, `kind:
instruction`, `name`, `long_name`, `description`, `definedBy`, `access`,
`assembly`, and `encoding`.

For a complete representation, also include the instruction semantics in
an `operation()` field.

For each instruction, provide:

- **Assembly syntax:** operands and their order. Register index operands
  follow a heuristic naming convention:
  - First character: register file indicator:
    - `x`: general purpose register (GPR)
    - `f`: floating-point register (FPR)
    - `v`: vector register (VR)
  - Source/destination indicator:
    - `s`: source
    - `d`: destination
  - Ordering indicator (as needed):
    - a number, starting at `1`.
  Examples:
  - `xd`: GPR destination register index
  - `fs1`: first FPR source register index
- **Encoding:** fixed opcode bits and every variable field, including split
  fields, signed immediates, implicit low bits, and excluded values.
- **Access:** `s`, `u`, `vs`, and `vu`, each set to `always`, `sometimes`, or
  `never`. Machine-mode `m` access defaults to `always` when omitted. Explain
  conditional access in `access_detail` and implement the corresponding runtime
  checks.
- **Behavior:** operands, result widths, sign or zero extension, memory and CSR
  effects, control flow, exceptional cases, and architecturally required
  ordering.
- **Other specified properties:** `data_independent_timing`,
  `pseudoinstructions`, and `hints` references when applicable.

`encoding` has a `match` string and a `variables` list. Bits
are written from most significant to least significant; `0` and `1` fix bits
and `-` marks variable bits. For example, this is the encoding from
`czero.eqz`:

```yaml
encoding:
  match: "0000111----------101-----0110011"
  variables:
    - name: xs2
      location: 24-20
    - name: xs1
      location: 19-15
    - name: xd
      location: 11-7
```

Decode variables can also use `sign_extend`, `left_shift`, `alias`, and `not`.
A split location such as `31|7|30-25|11-8` specifies how bits are concatenated.
When the encoding differs by XLEN, use `encoding.RV32` and `encoding.RV64` as
supported by the schema; use `definedBy` to restrict an instruction that exists
at only one XLEN.

Write `operation()` in IDL, using the decoded variables, register files, CSR
fields, parameters, and shared helpers. Reuse memory, jump, and exception
helpers so the instruction participates in the existing architecture semantics.
Guard behavior that depends on optional extensions or machine state. See [IDL
for Spec Writers](../idl/for-spec-writers.mdx).

## CSRs and CSR fields

Create a record for each new CSR, including separate architecturally visible
high-half or virtualized views when specified. The required top-level fields in
`csr_schema.json` are `$schema`, `kind: csr`, `name`, `long_name`, `length`,
`description`, `writable`, `priv_mode`, and `definedBy`. A complete record also
needs its addressing information and field definitions.

Provide the direct `address` when software accesses the CSR by its 12-bit CSR
number. For an indirect CSR, provide `indirect_address` and `indirect_slot`.
`priv_mode` is `M`, `S`, `U`, `VS`, or `D`; a VS-mode CSR requires
`virtual_address`. Specify length as `32`, `64`, `MXLEN`, `SXLEN`, `VSXLEN`, or
`XLEN`, according to the architectural definition.

Each field in the `fields` map needs:

- A description of its meaning, legal values, and effects.
- Either `location`, or both `location_rv32` and `location_rv64` if the field
  location differs depending on XLEN (like: always the high-order bit).
- Either a fixed `type`, or a configuration-dependent IDL `type()` to specify
  if the field is writable and/or hardware-updated.
- Either `reset_value`, or a configuration-dependent IDL `reset_value()`.
- Its own `definedBy` when it has additional applicability constraints. Without
  this key, it inherits the parent CSR's condition.
- `alias` when it represents another field or a portion of that field.

Use the field types that UDB defines:

| Type | Software access | Hardware updates | Restricted writes |
| --- | --- | --- | --- |
| `RO` | Read-only | No | Not applicable |
| `RO-H` | Read-only | Yes | Not applicable |
| `RW` | Read-write | No | No |
| `RW-R` | Read-write | No | Yes |
| `RW-H` | Read-write | Yes | No |
| `RW-RH` | Read-write | Yes | Yes |

Supply per-field `sw_write(csr_value)` for restricted writes; it is required
for fixed types `RW-R` and `RW-RH`. It receives the attempted whole-CSR value,
accessible through field names, and returns the value to store in that field.
Model legal-value filtering, ignored writes, side effects, and dependencies on
other fields according to the specification. Choosing a restricted type alone
does not describe its write behavior.

Provide CSR-level `sw_read()` when the software-visible read differs from the
stored field values. Without it, the read value is formed from the fields.
Represent hardware updates in the instruction operations or shared architecture
IDL that causes them; the `-H` type alone does not implement an update.

Model reset values without choosing an arbitrary implementation. The fixed
`reset_value` form accepts an integer or `UNDEFINED_LEGAL`; use `reset_value()`
for configuration-dependent behavior. Document reserved bits, access controls,
trap conditions, aliases, and relationships between low and high halves. Ensure
aliased views remain consistent in reads and writes. See [IDL in
CSRs](../idl/in-csrs.mdx) and `csr_schema.json` for callback details.

## Implementation-defined parameters

Create a separate `param/<PARAMETER_NAME>.yaml` for each implementation-defined
choice that affects architectural behavior. Names use uppercase letters,
digits, and underscores. Required fields in `param_schema.json` are `$schema`,
`kind: parameter`, `name`, `long_name`, `description`, `definedBy`, and
`schema`.

For each parameter, state what it controls, its units, the meaning of every
option, when it exists, and which behavior uses it. The `schema` is a JSON
Schema for the value: describe types, bounds, enumerated choices, and array
element or length constraints as needed. Use `requirements` for constraints
involving other parameters or extensions.

```yaml
$schema: param_schema.json#
kind: parameter
name: EXAMPLE_CAPACITY
long_name: Example storage capacity
description: |
  Number of entries provided by an implementation of Zexample.
definedBy:
  extension:
    name: Zexample
schema:
  type: integer
  minimum: 1
  maximum: 16
```

Reuse a parameter when several extensions control the same architectural
choice; update its `definedBy` to cover those extensions. Add conditional
applicability when the choice matters only under another option. Utilize
parameters in the relevant IDL so a configuration actually
selects the specified behavior.

Keep the range of permitted choices in the standard database.
(A tester/implementor can put the selected
values for a particular processor in its configuration's `params`.)
A schema `default` is merely documentation of a default, not a substitute
for establishing the values needed by a fully configured model.
An implementation choice described only in prose or hardcoded in an operation
is not fully represented as a configurable choice.

## Other architectural state and shared behavior

If the extension adds a register file, describe its registers, order, width
through `register_length()`, reset behavior, and any required `arch_read()` or
`arch_write(value)` behavior. Include ABI aliases and roles where needed.
An entirely new class of state may also require compiler
or generator support; a YAML record alone does not establish that support.
It is also fairly likely that a new register file will need enhancements
to the database schema.

For a new exception or interrupt code, produce a record with `$schema`, `kind`,
`name`, `display_name`, `num`, and `definedBy`. The interrupt `num` excludes
the high interrupt-indicator bit. Wire the cause into the behavior that raises
or delivers it, including applicable trap reporting and delegation behavior.

## Descriptions and generated families

Write descriptions as AsciiDoc format.
Configuration-dependent prose can use the supported
template tags or conditional text entries; see [Descriptions](./prose.md).

YAML fields whose keys end in `()` must use plain one-line scalars or literal
blocks (`|`). Do not use quoted or folded (`>`) scalars for IDL. See [IDL in
YAML](./idl-in-yaml.md).

For repeated instruction or CSR families, or CSR fields, use the repository's
`.layout` approach where appropriate. Then run `mise run gen` and review the
generated YAML changes.
Generated files identify their source template in the header. Do not edit
generated copies directly.

## Verification and completion

Prepare configurations that exercise the extension's supported XLENs, privilege
modes, versions, parameter choices, and relevant combinations with other
extensions. A partial configuration should require the extension explicitly; a
full configuration should select exact extension versions and parameter values.
See [Configurations](../use/configurations.md).

From a configured development checkout, run these checks, substituting the
actual names and paths for the illustrative ones:

```bash
uv run riscv-udb validate data
uv run riscv-udb validate encodings
uv run riscv-udb validate csrs
uv run riscv-udb validate cfg -c cfgs/my-extension.yaml
uv run riscv-udb validate idl -c cfgs/my-extension.yaml
uv run riscv-udb show extension Zexample
uv run riscv-udb generate extension-document -e Zexample -o gen/Zexample
mise run check
```

For a custom extension, use `--overlay <directory>` before
the command name in the `uv run riscv-udb` commands. Type-check each relevant
configuration. Review the generated extension document for missing
components, incorrect applicability, and unresolved text.

Preferably, run relevant existing tests using the ISS included in UDB: "Trusim".

Update goldens through `mise run gen:goldens` when affected, and review the
changes.

Before submitting, confirm:

- Every specification item is accounted for in a record, description,
  condition, or IDL body.
- New components and changes to existing components have correct version and
  applicability conditions, including configurations where the extension is
  absent.
- Instructions have complete decode and, preferably, operation models;
  CSRs have complete field, reset, access, and read/write models.
- Every implementation-defined choice has a legal domain and is connected to
  its consumers.
- Shared state, cause codes, discovery controls, and cross-extension effects
  are represented wherever the specification requires them.
- Relevant checks pass and generated artifacts contain the expected content.
