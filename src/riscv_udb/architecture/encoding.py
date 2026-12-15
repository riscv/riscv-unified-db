# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Data-only instruction-encoding and CSR-address overlap checks."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from riscv_udb.architecture.instruction_fields import EncodingFields, encoding_fields
from riscv_udb.conditions.expressions import XlenTerm, all_of
from riscv_udb.database.database import Csr, Instruction
from riscv_udb.errors import DataError

if TYPE_CHECKING:
    from riscv_udb.architecture.configured import ConfiguredArchitecture


class OverlapKind(StrEnum):
    CONFLICT = "conflict"
    ALIAS = "alias"
    DEFERRED = "deferred"


@dataclass(frozen=True, slots=True)
class InstructionEncoding:
    instruction: Instruction
    xlen: int
    length: int
    mask: int
    value: int
    exclusions: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class InstructionOverlap:
    left: Instruction
    right: Instruction
    xlen: int
    kind: OverlapKind


@dataclass(frozen=True, slots=True)
class CsrAddressKey:
    space: str
    address: int
    slot: int | None = None
    privilege: str | None = None


@dataclass(frozen=True, slots=True)
class CsrAddressOverlap:
    left: Csr
    right: Csr
    xlen: int
    key: CsrAddressKey
    kind: OverlapKind


def instruction_encodings(
    architecture: ConfiguredArchitecture, instruction: Instruction
) -> tuple[InstructionEncoding, ...]:
    """Return the declared encodings of *instruction* for RV32 and RV64."""
    result = []
    for xlen in (32, 64):
        fields = encoding_fields(architecture.database, instruction, xlen)
        if fields is not None:
            result.append(_instruction_encoding(instruction, fields))
    return tuple(result)


def _instruction_encoding(instruction: Instruction, fields: EncodingFields) -> InstructionEncoding:
    mask = int(fields.match.replace("0", "1").replace("-", "0"), 2)
    value = int(fields.match.replace("-", "0"), 2)
    exclusions = []
    for variable in fields.variables:
        positions = variable.bits[::-1]
        variable_mask = sum(1 << bit for bit in positions)
        for excluded in variable.exclusions:
            if excluded < 0 or excluded >> variable.width:
                raise DataError(
                    f"{instruction.path}: {variable.name} exclusion {excluded} does not fit"
                )
            if excluded & ((1 << variable.left_shift) - 1):
                continue
            encoded = excluded >> variable.left_shift
            placed = sum(1 << bit for index, bit in enumerate(positions) if encoded >> index & 1)
            exclusions.append((variable_mask, placed))
    return InstructionEncoding(
        instruction, fields.xlen, fields.length, mask, value, tuple(exclusions)
    )


def instruction_overlaps(
    architecture: ConfiguredArchitecture,
    instructions: Iterable[Instruction],
) -> tuple[InstructionOverlap, ...]:
    from riscv_udb.architecture.configured import QueryPresence

    encoded = {
        instruction.name: instruction_encodings(architecture, instruction)
        for instruction in instructions
    }
    records = {instruction.name: instruction for instruction in instructions}
    result: list[InstructionOverlap] = []
    for left_name, right_name in combinations(sorted(records), 2):
        left = records[left_name]
        right = records[right_name]
        if _is_hint_pair(left, right):
            continue
        xlens = set()
        for left_encoding in encoded[left_name]:
            for right_encoding in encoded[right_name]:
                if left_encoding.xlen != right_encoding.xlen:
                    continue
                if not _encodings_overlap(left_encoding, right_encoding):
                    continue
                xlens.add(left_encoding.xlen)
        for xlen in sorted(xlens):
            presence = architecture.condition_presence(
                all_of(
                    architecture._defined_by(left),
                    architecture._defined_by(right),
                    XlenTerm(xlen),
                )
            )
            if presence is QueryPresence.ABSENT:
                kind = OverlapKind.ALIAS
            elif presence is QueryPresence.DEFERRED:
                kind = OverlapKind.DEFERRED
            else:
                kind = OverlapKind.CONFLICT
            result.append(InstructionOverlap(left, right, xlen, kind))
    return tuple(result)


def csr_address_overlaps(
    architecture: ConfiguredArchitecture,
    csrs: Iterable[Csr],
) -> tuple[CsrAddressOverlap, ...]:
    from riscv_udb.architecture.configured import QueryPresence

    by_key: dict[CsrAddressKey, list[Csr]] = {}
    for csr in csrs:
        for key in _csr_keys(csr):
            by_key.setdefault(key, []).append(csr)

    result: list[CsrAddressOverlap] = []
    for key in sorted(
        by_key, key=lambda item: (item.space, item.privilege or "", item.address, item.slot or 0)
    ):
        for left, right in combinations(sorted(by_key[key], key=lambda item: item.name), 2):
            for xlen in (32, 64):
                presence = architecture.condition_presence(
                    all_of(
                        architecture._defined_by(left),
                        architecture._defined_by(right),
                        XlenTerm(xlen),
                    )
                )
                if presence is QueryPresence.ABSENT:
                    kind = OverlapKind.ALIAS
                elif presence is QueryPresence.DEFERRED:
                    kind = OverlapKind.DEFERRED
                else:
                    kind = OverlapKind.CONFLICT
                result.append(CsrAddressOverlap(left, right, xlen, key, kind))
    return tuple(result)


def _encodings_overlap(left: InstructionEncoding, right: InstructionEncoding) -> bool:
    if left.length != right.length:
        return False
    shared = left.mask & right.mask
    if (left.value ^ right.value) & shared:
        return False
    fixed_mask = left.mask | right.mask
    fixed_value = (left.value & left.mask) | (right.value & right.mask)
    clauses: list[tuple[tuple[int, bool], ...]] = []
    for mask, value in (*left.exclusions, *right.exclusions):
        clause = []
        satisfied = False
        for bit in range(left.length):
            flag = 1 << bit
            if not mask & flag:
                continue
            excluded_bit = bool(value & flag)
            if fixed_mask & flag:
                if bool(fixed_value & flag) != excluded_bit:
                    satisfied = True
                    break
            else:
                clause.append((bit, not excluded_bit))
        if satisfied:
            continue
        if not clause:
            return False
        clauses.append(tuple(clause))
    return _clauses_satisfiable(tuple(clauses), {})


def _clauses_satisfiable(
    clauses: tuple[tuple[tuple[int, bool], ...], ...], assignment: dict[int, bool]
) -> bool:
    remaining: list[tuple[tuple[int, bool], ...]] = []
    for clause in clauses:
        undecided = []
        for variable, value in clause:
            current = assignment.get(variable)
            if current is None:
                undecided.append((variable, value))
            elif current == value:
                break
        else:
            if not undecided:
                return False
            remaining.append(tuple(undecided))
    if not remaining:
        return True
    variable = min(remaining, key=len)[0][0]
    for value in (False, True):
        assignment[variable] = value
        if _clauses_satisfiable(tuple(remaining), assignment):
            assignment.pop(variable, None)
            return True
    assignment.pop(variable, None)
    return False


def _is_hint_pair(left: Instruction, right: Instruction) -> bool:
    return right.name in _hint_names(left) or left.name in _hint_names(right)


def _hint_names(instruction: Instruction) -> set[str]:
    result = set()
    hints = instruction.data.get("hints", ())
    if not isinstance(hints, Sequence) or isinstance(hints, (str, bytes)):
        return result
    for hint in hints:
        if isinstance(hint, Mapping) and isinstance(hint.get("$ref"), str):
            path = hint["$ref"].split("#", 1)[0]
            result.add(PurePosixPath(path).stem)
    return result


def _csr_keys(csr: Csr) -> tuple[CsrAddressKey, ...]:
    result = []
    address = csr.data.get("address")
    if isinstance(address, int) and not isinstance(address, bool):
        result.append(CsrAddressKey("direct", address))
    virtual = csr.data.get("virtual_address")
    if isinstance(virtual, int) and not isinstance(virtual, bool):
        result.append(CsrAddressKey("virtual", virtual))
    indirect = csr.data.get("indirect_address")
    slot = csr.data.get("indirect_slot")
    if (
        isinstance(indirect, int)
        and not isinstance(indirect, bool)
        and isinstance(slot, int)
        and not isinstance(slot, bool)
    ):
        privilege = csr.data.get("priv_mode")
        result.append(
            CsrAddressKey(
                "indirect", indirect, slot, privilege if isinstance(privilege, str) else None
            )
        )
    return tuple(result)


__all__ = [
    "CsrAddressKey",
    "CsrAddressOverlap",
    "InstructionEncoding",
    "InstructionOverlap",
    "OverlapKind",
    "csr_address_overlaps",
    "instruction_encodings",
    "instruction_overlaps",
]
