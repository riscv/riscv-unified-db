---
title: Configurations
sidebar_position: 2
---

# Configurations

A **configuration** is a YAML file that describes a RISC-V system or family of systems by specifying which extensions are implemented, what their parameter values are, and how implementation-defined behavior is resolved. Configurations control how UDB generates artifacts — from fully general tools to highly specialized ISS code — and also provide a **standard machine-readable format** for precisely describing RISC-V implementations.

A configuration can also declare the [overlay](./overlays.md) that it needs, with `arch_overlay`. You must still give the overlay directory with `--overlay`.

:::tip[Schema Reference]
For the complete technical schema definition including all fields and validation rules, see the [Configuration Schema Reference](/docs/schemas/v0.1/config_schema).
:::

## Why Configurations Exist

The RISC-V ISA is highly modular and leaves many details up to implementers:

- **Extension selection**: Does this system support floating-point? Vector? Compressed instructions?
- **MXLEN**: Is this a 32-bit or 64-bit M-mode machine (or does it support both)?
- **Parameters**: How wide is the physical address space? Are misaligned accesses supported? What exceptions are reported in `mtval`?
- **Optional features**: Is the `misa` CSR implemented? Can extensions be dynamically enabled/disabled?

UDB's specification data describes **all possible behaviors** across the entire RISC-V design space. A configuration lets you specify **how much you know** about the target system — from nothing (the full design space) to everything (a specific implementation) — and UDB generates artifacts appropriate to that level of specificity.

## The Three Types of Configurations

UDB supports three levels of specificity, each serving different use cases:

### 1. Fully Configured (`type: fully configured`)

**Specifies every parameter and extension** — represents a single concrete implementation.

Every implementation-defined choice is pinned to a value. This is what you use to model a real hardware design or generate an ISS for a specific chip.

**Example**: `cfgs/mc100-32-full-example.yaml` — a complete MC100-32 processor configuration with all extensions, parameters, and CSR behaviors fully specified.

**Use cases**:

- Generating a configuration-specific ISS for a shipping product
- Producing documentation for a specific chip
- Checking a design against a RISC-V profile

**Key property**: All semantic ([IDL](../idl/overview.mdx)) code can be fully evaluated and optimized; no unknowns remain. Generated artifacts are tailored to this exact configuration.

### 2. Partially Configured (`type: partially configured`)

**Specifies some parameters and extensions, leaving others unspecified** — represents a family of implementations that share common characteristics.

**Example**: `cfgs/rv32.yaml` — specifies `MXLEN: 32` and requires the `I` and `Sm` extensions, but leaves all other parameters and optional extensions unspecified. This describes "any RV32 system."

**Use cases**:

- Generating documentation or test suites that apply to a range of implementations
- Building tools for a product line or processor family
- Exploring "what if" scenarios (e.g., "what instructions are available if we add the `V` extension?")
- Defining a baseline for vendor-specific customization

**Key property**: Some IDL expressions can be evaluated (those depending only on known parameters), but code paths that depend on unknown parameters remain conditional. Generated artifacts must handle the full range of possibilities for unspecified parameters.

### 3. Unconfigured (`type: unconfigured`)

**Specifies nothing** — represents the entire RISC-V design space with no constraints.

The special configuration **`_`** (underscore) is the canonical unconfigured architecture.

**Example**: `cfgs/_.yaml` — describes "any RVI-standard architecture" with no parameters set, not even `MXLEN`.

**Use cases**:

- Building general-purpose tooling that works across all RISC-V systems (assemblers, disassemblers, debuggers)
- Studying the full scope of the ISA without implementation assumptions
- Generating schemas and abstract models

**Key property**: No configuration-dependent IDL expressions can be evaluated at compile time; all parameter-dependent behavior must be preserved in generated artifacts. Generated code must be maximally generic.

## Configuration File Structure

All configuration files share a common YAML structure:

```yaml
$schema: config_schema.json#
kind: architecture configuration
type: fully configured | partially configured | unconfigured
name: MyConfig
description: A brief description of this configuration

# Full configs only: exact extensions and versions
implemented_extensions: # Omit for partial/unconfigured
  - [ExtName, "version"]

# Partial configs only: minimum extension requirements
mandatory_extensions: # Omit for full/unconfigured
  - name: "ExtName"
    version: ">= min_version"

# Full and partial configs only: parameter values
params: # Omit for unconfigured
  PARAM_NAME: value

# Optional: the name of the overlay that this configuration needs
arch_overlay: my_overlay
```

`riscv-udb` does not load the overlay from `arch_overlay`. Give the overlay directory with
`--overlay`, and the directory name must be the same as `arch_overlay`. See
[Overlays](./overlays.md).

See the [Configuration Schema Reference](/docs/schemas/v0.1/config_schema) for the complete reference.

## Bundled configurations

The `riscv-udb` package includes these configurations. Give the name to `-c`:

| Name | Configuration |
| --- | --- |
| `_` | Unconfigured: every extension and parameter value is possible |
| `rv32`, `rv64` | Partial: any RV32 or RV64 system |
| A profile name, for example `RVA23U64` | Partial: any implementation of the profile |

The profile configurations are `RVA20S64`, `RVA20U64`, `RVA22S64`, `RVA22U64`, `RVA23S64`,
`RVA23U64`, `RVA23p1S64`, `RVB23S64`, `RVB23U64`, `RVB23p1S64`, `RVI20U32`, and `RVI20U64`. Each
one lists the extensions and parameters of the profile, and the extensions and parameters that
they require. To make a configuration for your implementation, start from a copy of one of the
files in `cfgs/profile/` in the repository, and add your choices.

```bash
riscv-udb inspect extensions -c RVA23U64
riscv-udb validate cfg -c RVA23U64
```

For all other configurations, give the path of the file.

## Validate a Configuration

To check that a configuration is satisfiable and complete, run:

```bash
riscv-udb validate cfg -c my-config.yaml
```

`-c` takes a [bundled name](#bundled-configurations) or the path of a configuration file.
