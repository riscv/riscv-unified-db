# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Instruction encodings, CSR addresses, and exception codes as C, SystemVerilog, or Go.

``encoding`` is the public function. ``select`` collects the content once. Each
``format_*`` function writes the same content in the syntax of one language.

The extension filter selects each record whose ``definedBy`` names a selected extension,
or an extension that a selected extension requires.
With one XLEN, a record is left out if its ``definedBy`` is false for that XLEN. This is
not a presence query for a configuration.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, TypeAlias

from riscv_udb.architecture.instruction_fields import InstructionFieldBuilder
from riscv_udb.conditions.expressions import (
    AllOf,
    Condition,
    EvaluationContext,
    ExtensionTerm,
    TruthValue,
    parse_condition,
)
from riscv_udb.database.database import Database, Record
from riscv_udb.errors import DataError

EncodingFormat: TypeAlias = Literal["c", "sv", "go"]


def generate_encoding(
    database: Database,
    format: EncodingFormat = "c",
    *,
    xlen: Literal[32, 64] | None = None,
    extensions: Iterable[str] | None = None,
    package_name: str = "riscv_decode_package",
) -> str:
    """Return the instruction encodings, CSR addresses, and exception codes.

    All formats have the same content. Without *xlen*, they have RV32 and RV64. Without
    *extensions*, they have all instructions. *package_name* is the SystemVerilog package.
    """
    content = select(
        database, xlen=xlen, extensions=None if extensions is None else tuple(extensions)
    )
    if format == "c":
        return format_c(content)
    if format == "sv":
        return format_sv(content, package_name)
    if format == "go":
        return format_go(content)
    raise ValueError(f"unknown encoding format {format!r}; use 'c', 'sv', or 'go'")


class EncodingGeneratorError(DataError):
    """The encoding formats cannot represent the data."""


@dataclass(frozen=True, slots=True)
class Encoding:
    """One instruction encoding. *match* has one character per bit: ``0``, ``1``, or ``-``."""

    name: str
    match: str

    @property
    def value(self) -> int:
        return int(self.match.replace("-", "0"), 2)

    @property
    def mask(self) -> int:
        return int("".join("0" if char == "-" else "1" for char in self.match), 2)


@dataclass(frozen=True, slots=True)
class Encodings:
    """The content of all formats, sorted. Each CSR and exception is ``(name, number)``.

    Names are lower case, as in the data. ``macro(name)`` gives the C and SV identifier.
    """

    instructions: tuple[Encoding, ...]
    csrs: tuple[tuple[str, int], ...]
    exceptions: tuple[tuple[str, int], ...] = ()


def macro(name: str) -> str:
    """Return the upper-case identifier of a name, for example ``FCVT_W_S``."""
    return name.replace(".", "_").upper()


def select(
    database: Database,
    *,
    xlen: int | None = None,
    extensions: Sequence[str] | None = None,
) -> Encodings:
    """Collect the encodings of *database*.

    Without *xlen*, include RV32 and RV64. An instruction with a different RV32
    encoding then has a second entry with the suffix ``_rv32``. With *extensions*,
    include each record whose ``definedBy`` names one of them or an extension that they
    require. Without *extensions*, include all instructions and CSRs.
    """
    if xlen not in (None, 32, 64):
        raise EncodingGeneratorError(f"unsupported XLEN {xlen!r}")
    enabled = None if extensions is None else _with_required(database, _split(extensions))
    xlens = (64, 32) if xlen is None else (xlen,)
    instructions = _instructions(database, xlens, enabled)
    csrs = _csrs(database, xlens, enabled)
    codes = exception_names((code.name, code.number) for code in database.exception_codes)
    for kind, names in (
        ("instruction", [item.name for item in instructions]),
        ("CSR", [name for name, _ in csrs]),
        ("exception", [name for name, _ in codes]),
    ):
        _check_identifiers(kind, names)
    return Encodings(instructions, csrs, codes)


def _split(extensions: Sequence[str]) -> frozenset[str]:
    if isinstance(extensions, str):
        extensions = (extensions,)
    return frozenset(
        part.strip() for item in extensions for part in item.split(",") if part.strip()
    )


def _with_required(database: Database, names: frozenset[str]) -> frozenset[str]:
    """Add the extensions that *names* always require. For example, ``A`` requires ``Zaamo``.

    Only the ``allOf`` parts of ``requirements`` count. An alternative is not required.
    """
    found = set(names)
    pending = list(names)
    while pending:
        name = pending.pop()
        try:
            extension = database.extension(name)
        except DataError:
            continue
        raw = [extension.get("requirements")]
        raw += [version.get("requirements") for version in extension.get("versions", ())]
        for value in raw:
            if value is None:
                continue
            for required in _required(parse_condition(value, source=str(extension.path))):
                if required not in found:
                    found.add(required)
                    pending.append(required)
    return frozenset(found)


def _required(condition: Condition):
    if isinstance(condition, ExtensionTerm):
        yield condition.name
    elif isinstance(condition, AllOf):
        for child in condition.children:
            yield from _required(child)


def _selected(record, xlens: tuple[int, ...], enabled: frozenset[str] | None) -> bool:
    """Return True if ``definedBy`` names an enabled extension and allows one of *xlens*."""
    condition = record.defined_by
    if enabled is not None and enabled.isdisjoint(condition.extension_names):
        return False
    return len(xlens) > 1 or condition.evaluate(EvaluationContext(xlen=xlens[0])) is not (
        TruthValue.FALSE
    )


def _check_identifiers(kind: str, names: Sequence[str]) -> None:
    seen: dict[str, str] = {}
    for name in names:
        identifier = macro(name)
        if re.fullmatch(r"[A-Z_][A-Z_0-9]*", identifier) is None:
            raise EncodingGeneratorError(f"invalid {kind} identifier: {identifier!r}")
        if identifier in seen:
            raise EncodingGeneratorError(
                f"{kind} identifier collision: {seen[identifier]!r} and {name!r}"
            )
        seen[identifier] = name


def _instructions(database, xlens: tuple[int, ...], enabled) -> tuple[Encoding, ...]:
    builder = InstructionFieldBuilder(database)
    found: dict[str, Encoding] = {}
    for record in database.instructions:
        if not _selected(record, xlens, enabled):
            continue
        descriptor = builder.describe(record)
        raw = record.get("encoding", record.get("format", {}))
        if "RV32" not in raw and "RV64" not in raw:
            found[record.name] = Encoding(record.name, descriptor.encodings[0].match)
            continue
        branches = {encoding.xlen: encoding.match for encoding in descriptor.encodings}
        for xlen in xlens:
            if f"RV{xlen}" not in raw:
                continue
            match = branches.get(xlen)
            if match is None:
                raise _error(record, "encoding", f"declared RV{xlen} branch has no descriptor")
            name = record.name
            if len(xlens) == 2 and xlen == 32:
                if branches.get(64) == match:
                    continue
                name += "_rv32"
            found[name] = Encoding(name, match)
    return tuple(sorted(found.values(), key=lambda item: item.name))


def _csrs(database, xlens: tuple[int, ...], enabled) -> tuple[tuple[str, int], ...]:
    found: dict[int, str] = {}
    # When two CSRs have the same address, the last one in path order is used.
    for record in sorted(database.csrs, key=lambda item: str(item.path)):
        if not _selected(record, xlens, enabled):
            continue
        address, indirect = record.get("address"), record.get("indirect_address")
        if address is None and indirect is None:
            continue
        if address is None:
            address = indirect
        try:
            address = address if type(address) is int else int(address, 0)
        except (TypeError, ValueError) as error:
            raise _error(record, "address", f"invalid CSR address {address!r}") from error
        if address < 0:
            raise _error(record, "address", "CSR address must be nonnegative")
        found[address] = record.name
    return tuple((name, address) for address, name in sorted(found.items()))


def exception_names(codes: Iterable[tuple[str, int]]) -> tuple[tuple[str, int], ...]:
    """Sort ``(name, number)`` by number. Keep the first name of each number, as an identifier."""
    found: dict[int, str] = {}
    for name, number in sorted(codes, key=lambda item: item[1]):
        found.setdefault(number, re.sub(r"[ /-]", "_", name.lower()))
    return tuple((name, number) for number, name in found.items())


def _error(record: Record, field: str, message: str) -> EncodingGeneratorError:
    span = record.source_at(field)
    return EncodingGeneratorError(f"{span.label if span else record.path}#/{field}: {message}")


# Spike's encoding.h has these field masks. They do not come from the data.
_C_FIELDS = {
    "csr": (31, 20),
    "funct3": (14, 12),
    "funct5": (31, 27),
    "funct7": (31, 25),
    "imm_b": (31, 25),
    "imm_i": (31, 20),
    "imm_j": (31, 12),
    "imm_s": (31, 25),
    "imm_u": (31, 12),
    "opcode": (6, 0),
    "pred": (27, 24),
    "rd": (11, 7),
    "rm": (14, 12),
    "rs1": (19, 15),
    "rs2": (24, 20),
    "rs3": (31, 27),
    "succ": (23, 20),
    "zimm": (19, 15),
}


def format_c(content: Encodings) -> str:
    """Return a C header with the macros of Spike's ``encoding.h``."""

    def lines(items) -> str:
        return "".join(f"{item}\n" for item in items)

    fields = (
        f"#define INSN_FIELD_{name.upper()} 0x{((1 << (high - low + 1)) - 1) << low:x}"
        f"  /* {high}-{low} */"
        for name, (high, low) in _C_FIELDS.items()
    )
    insts = [(macro(item.name), item) for item in content.instructions]
    csrs = [(macro(name), address) for name, address in content.csrs]
    codes = [(macro(name), name, number) for name, number in content.exceptions]
    match_masks = lines(
        f"#define MATCH_{n} 0x{i.value:x}\n#define MASK_{n} 0x{i.mask:x}" for n, i in insts
    )
    return f"""/* SPDX-License-Identifier: BSD-3-Clause-Clear */
/* Copyright (c) 2023 RISC-V International */
/*
 * This file is auto-generated by riscv-unified-db
 */

#ifndef RISCV_ENCODING_H
#define RISCV_ENCODING_H
{match_masks}
{lines(f"#define CSR_{n} 0x{address:x}" for n, address in csrs)}
{lines(f"#define CAUSE_{n} 0x{number:x}" for n, _, number in codes)}
{lines(fields)}#endif
#ifdef DECLARE_INSN
{lines(f"DECLARE_INSN({n.lower()}, MATCH_{n}, MASK_{n})" for n, _ in insts)}#endif
#ifdef DECLARE_CSR
{lines(f"DECLARE_CSR({n.lower()}, CSR_{n})" for n, _ in csrs)}#endif
#ifdef DECLARE_CAUSE
{lines(f'DECLARE_CAUSE("{name}", CAUSE_{n})' for n, name, _ in codes)}#endif
"""


def format_sv(content: Encodings, package_name: str = "riscv_decode_package") -> str:
    """Return a SystemVerilog package. Instructions are 32-bit wildcard patterns."""
    if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", package_name) is None:
        raise EncodingGeneratorError(f"invalid SystemVerilog package identifier: {package_name!r}")
    if any(address > 0xFFF for _, address in content.csrs):
        raise EncodingGeneratorError("SystemVerilog CSR addresses must fit 12 bits")
    if any(number >= 64 for _, number in content.exceptions):
        raise EncodingGeneratorError("SystemVerilog exception numbers must fit 6 bits")
    params = []
    for item in content.instructions:
        if len(item.match) not in (16, 32):
            raise EncodingGeneratorError(
                f"{item.name}: SystemVerilog decode needs a 16- or 32-bit encoding"
            )
        pattern = item.match.replace("-", "?").rjust(32, "?")
        params.append(("logic [31:0]", macro(item.name), f"32'b{pattern}"))
    for name, address in content.csrs:
        params.append(("logic [11:0]", f"CSR_{macro(name)}", f"12'h{address:03x}"))
    width = max((len(name) for _, name, _ in params), default=0)
    codes = [(f"CAUSE_{macro(name)}", number) for name, number in content.exceptions]
    code_width = max((len(name) for name, _ in codes), default=0)
    lines = ["/* Automatically generated by UDB */", f"package {package_name};"]
    lines += [f"  localparam {kind} {name.ljust(width)} = {value};" for kind, name, value in params]
    lines += [f"  localparam logic [5:0] {n.ljust(code_width)} = 6'h{v:02x};" for n, v in codes]
    return "\n".join(lines) + "\n\nendpackage\n"


def format_go(content: Encodings) -> str:
    """Return the ``encode`` function and the ``csrs`` and ``causes`` maps for Go.

    The Go package supplies an ``A<INSTRUCTION>`` constant for each instruction. For Go's
    RISC-V assembler (``cmd/internal/obj/riscv``), select RV64 and the extensions that
    it supports.
    """
    if any(address > 0xFFFF for _, address in content.csrs):
        raise EncodingGeneratorError("Go CSR addresses must fit uint16")
    if any(number > 0xFF for _, number in content.exceptions):
        raise EncodingGeneratorError("Go exception numbers must fit uint8")
    lines = [
        "// Code generated by riscv-udb generate encoding --format go; DO NOT EDIT.",
        "package riscv",
        "",
        'import "cmd/internal/obj"',
        "",
        "type inst struct {",
        "\topcode uint32",
        "\tfunct3 uint32",
        "\trs1    uint32",
        "\trs2    uint32",
        "\tcsr    int64",
        "\tfunct7 uint32",
        "}",
        "",
        "func encode(a obj.As) *inst {",
        "\tswitch a {",
    ]
    seen: set[str] = set()
    for item in content.instructions:
        name = "A" + item.name.upper().replace(".", "")
        if name in seen:
            raise EncodingGeneratorError(f"Go instruction identifier collision: {name}")
        seen.add(name)
        value = item.value
        csr = (value >> 20) & 0xFFF
        fields = (value & 0x7F, (value >> 12) & 7, (value >> 15) & 31, (value >> 20) & 31)
        lines.append(f"  case {name}:")
        lines.append(
            f"    return &inst{{ {', '.join(map(hex, fields))}, "
            f"{csr - 0x1000 if csr >= 0x800 else csr}, {hex((value >> 25) & 0x7F)} }}"
        )
    lines += ["  }", "\treturn nil", "}", "", "var csrs = map[uint16]string {"]
    lines += [f'{hex(address)} : "{name.upper()}",' for name, address in content.csrs]
    lines += ["}", "", "var causes = map[uint8]string {"]
    lines += [f'{hex(number)} : "{macro(name)}",' for name, number in content.exceptions]
    lines.append("}")
    return "\n".join(lines) + "\n"
