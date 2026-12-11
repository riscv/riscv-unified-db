---
title: C++ ISS (Trusim)
sidebar_position: 5
---

# C++ ISS (Trusim)

Trusim is an instruction set simulator (ISS). The UDB C++ hart generator
(`riscv-udb generate cpp-hart`) generates its sources. The C++ runtime that the generated sources use
is in `src/riscv_udb/generators/cpp_hart/runtime/`.

To build Trusim, you need a [checkout](../develop/setup.md) and a C++23 compiler.

## Build Trusim

Run this command in the repository root:

```bash
mise run build:hart -c <configuration> [OPTIONS...] [targets...]
```

```text
CONFIGURATION:
  A configuration name or file. The default is rv64.
  Most common:
    rv32
    rv64

OPTIONS:
  --build-type <Debug|RelWithDebInfo|Release|Asan>
    Debug: debug symbols for GDB, no optimization
    RelWithDebInfo: debug symbols with optimization (default)
    Release: optimized build
    Asan: enables AddressSanitizer

  --ignore-undefined
    Permit operations on bitfields with undefined bits.

TARGETS:
  CMake targets to build. The default is iss.
```

The build output is in `gen/cpp-hart/<configuration>-<build-type>/build/`.

Example:

```bash
mise run build:hart -c rv64 --build-type Debug --ignore-undefined
```

To build and run the C++ hart unit tests, run `mise run test:hart`.

## Run Trusim

```text
UDB ISS
Usage: ./gen/cpp-hart/rv64-Debug/build/iss [OPTIONS] [elf_file]

Positionals:
  elf_file TEXT               File to run

Options:
  -h,--help                   Print this help message and exit
  -m,--model TEXT             Hart model
  -c,--cfg TEXT               Hart configuration file
  --mm,--memory-map TEXT      Memory map file
  -p,--gdbport UINT           GDB port
  -t,--trace TEXT ...         Tracers to enable
  -l,--list-configs           List available configurations
  -g,--gdb                    GDB Debugger mode
  --halt                      Halt before execution and wait for debugger to attach
```

```text
Details:
  Hart model:
    rv32, rv64

  Hart configuration file:
    A configuration file. See the cfgs/ directory of the repository.

  Memory map file:
    Optional memory map description in JSON format.
    See cfgs/memmap.json for an example.

  GDB debugger mode:
    Use Trusim as a GDB server to debug a RISC-V application with GDB.

  GDB port:
    Optional. The port that the GDB server listens on. The default is 2159.

  Tracers to enable:
    inst - instruction trace
    mem  - memory access trace
```

## Trusim tracers

Two tracers are available. The instruction tracer shows the instructions and the register
state during execution. The memory tracer shows the read and write accesses to SoC memory. The
trace output goes to the console. Support for other trace output devices is in development.

### Instruction trace

`--trace inst`

```text
PC 8000063c addi x7, x0, 15
R x0 0
R= x7 f
PC 80000640 bne x2, x7, 68
R x2 f
R x7 f
PC 80000644 addi x3, x0, 36
R x0 0
R= x3 24
PC 80000648 addi x1, x0, 32
R x0 0
R= x1 20
PC 8000064c add x2, x1, x0
R x1 20
R x0 0
R= x2 20
```

### Memory trace

`--trace mem`

```text
MEM:RD 80000564
MEM:RD 80000566
MEM:RD 80000568
MEM:RD 8000056a
MEM:RD 80000550
MEM:RD 80000552
MEM:RD 80000554
MEM:RD 80000556
MEM:RD 80000558
MEM:RD 8000055a
MEM:RD 8000055c
MEM:RD 8000055e
MEM:RD 80000560
```

You can enable more than one tracer. The console output then contains the output of all
enabled tracers, merged.
