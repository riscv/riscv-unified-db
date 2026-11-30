# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""IDL semantic type system.

This module has no dependency on ``udb.idl.parser``/``udb.idl.ast`` or on
``udb.architecture.configured``. Where a type needs an AST node or an architecture
object, this module declares a small ``typing.Protocol`` with only the
members it uses. The real classes (``FunctionDefAst``, ``Csr``,
``CsrField``, ...) satisfy the protocol structurally.

Design notes
------------

1. **Value semantics, not mutation.** Every ``Type`` is immutable (a custom
   ``__setattr__`` raises after construction). ``qualify``, ``make_const``,
   ``make_signed``, ``make_global``, and ``make_known`` each return a **new**
   ``Type`` with the qualifier added, built with a private ``_replace()``
   helper (``copy.copy`` + ``__setstate__``, which bypasses the guard).
   Because types are immutable, there is no ``clone()`` method and it is
   always safe to share a ``Type`` instance.

2. **``Type.name`` is a property.** ``name`` dispatches on ``kind`` (for
   ``bits`` it computes ``"Bits<N>"``; for ``enum``/``bitfield``/``function``
   it reads the stored name; for ``csr``/``enum_ref`` it delegates). The
   stored value is the private field ``raw_name``. Likewise ``width``,
   ``sub_type``, ``tuple_types``, and ``enum_class`` are private fields
   (``_width``, ``_sub_type``, ``_tuple_types``, ``_enum_class``) exposed by
   properties that raise if the value is not set.

3. **Hand-written immutable classes, not ``@dataclass``.** Most of this
   codebase uses ``@dataclass(frozen=True, slots=True)`` (see
   ``udb/domains.py``). ``Type`` and its subclasses are hand-written classes
   with ``__slots__`` instead, because: (a) each subclass has its own
   positional constructor (e.g. ``EnumerationType(type_name, element_names,
   element_values, *, builtin=False)``), which does not map onto dataclass
   field inheritance without kw-only contortions; and (b)
   ``EnumerationType.ref_type`` is self-referential (``ref_type =
   Type(ENUM_REF, enum_class=self)``), which would make a dataclass-derived
   structural ``__hash__``/``__eq__`` recurse forever. No subclass has a
   public mutator. A shared ``__setattr__`` override enforces immutability.

4. **Equality is two separate things.** ``__eq__``/``__hash__`` are
   deliberately narrow: ``__eq__`` switches on the *other* operand's kind and
   only supports ``bits``/``enum_ref``. It raises for all other kinds.
   ``equal_to()`` is the complete, qualifier-blind structural equality. Use
   it to compare types of any kind. Do not rely on ``==`` for kinds other
   than ``bits``/``enum_ref``.

5. **Bare-kind arguments.** ``equal_to()``, ``comparable_to()``, and
   ``convertable_to()`` accept a bare ``TypeKind``. They convert it with the
   module-level ``_type_from_kind()`` helper. That helper builds a
   placeholder ``Type``, and uses ``width=WIDTH_UNKNOWN`` for ``BITS``. Every
   branch that inspects a bare ``bits`` kind reads only ``rhs.kind``, never
   the placeholder width.

6. **CSR comparison.** ``comparable_to()`` compares two different CSR types
   by ``csr.max_length``, because the ``Csr`` interface has no ``width``.

7. **Array defaults.** ``default()`` for an array calls
   ``sub_type.default()`` once per element, so the elements are independent
   values.
"""

from __future__ import annotations

import copy
import warnings
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import (
    Any,
    Final,
    Literal,
    NoReturn,
    Protocol,
    runtime_checkable,
)

from udb.idl.errors import IdlInternalError

__all__ = [
    "BITS1_TYPE",
    "BITS32_TYPE",
    "BITS64_TYPE",
    "BITS_UNKNOWN_TYPE",
    "BOOL_TYPE",
    "CONST_BITS_UNKNOWN_TYPE",
    "CONST_BOOL_TYPE",
    "POSSIBLY_UNKNOWN_BITS1_TYPE",
    "STRING_TYPE",
    "VOID_TYPE",
    "WIDTH_UNKNOWN",
    "BitfieldType",
    "CsrFieldLike",
    "CsrLike",
    "CsrType",
    "EnumerationType",
    "FunctionBodyLike",
    "FunctionCallLike",
    "FunctionDefinitionLike",
    "FunctionType",
    "Qualifier",
    "RegFileElementType",
    "RvalueLike",
    "StructType",
    "SymbolTableLike",
    "Type",
    "TypeKind",
    "Width",
    "WidthExpression",
    "XregType",
]

#: Sentinel width for a ``Type`` whose width is not known at compile time
#: (e.g. a dynamically-sized CSR or register). A plain string, not a dedicated
#: sentinel object, so it round-trips through JSON/YAML.
WIDTH_UNKNOWN: Final = "unknown"

#: A ``Type``'s width: either a compile-time-known bit count, or ``WIDTH_UNKNOWN``.
Width = int | Literal["unknown"]


class TypeKind(StrEnum):
    """Kinds of IDL type."""

    VOID = "void"
    BOOLEAN = "boolean"
    BITS = "bits"
    ENUM = "enum"
    ENUM_REF = "enum_ref"
    BITFIELD = "bitfield"
    STRUCT = "struct"
    ARRAY = "array"
    TUPLE = "tuple"
    FUNCTION = "function"
    CSR = "csr"
    DONTCARE = "dontcare"
    STRING = "string"


class Qualifier(StrEnum):
    """Type qualifiers."""

    CONST = "const"
    SIGNED = "signed"
    GLOBAL = "global"
    KNOWN = "known"


@runtime_checkable
class WidthExpression(Protocol):
    """A parsed IDL expression whose value determines an unknown-width ``Type``'s width.

    Nothing in ``Type`` calls a method on this value. ``Type`` only carries
    it so that callers can evaluate it. No members are required.
    """


@runtime_checkable
class CsrFieldLike(Protocol):
    """Structural interface of a CSR field.

    The boolean predicates, ``exists``, and ``reset_value`` are properties.
    ``type(base)`` returns the field type for a base.
    """

    @property
    def name(self) -> str: ...
    @property
    def defined_in_all_bases(self) -> bool: ...
    @property
    def defined_in_base32(self) -> bool: ...
    @property
    def defined_in_base64(self) -> bool: ...
    @property
    def base64_only(self) -> bool: ...
    @property
    def base32_only(self) -> bool: ...
    def location(self, base: int | None = None) -> range: ...
    def width(self, base: int | None) -> int: ...
    def type(self, base: int | None) -> str | None: ...
    @property
    def exists(self) -> bool: ...
    @property
    def reset_value(self) -> object: ...


@runtime_checkable
class CsrLike(Protocol):
    """Structural interface of a CSR."""

    @property
    def name(self) -> str: ...
    def length(self, base: int | None) -> int | None: ...
    @property
    def max_length(self) -> int: ...
    def dynamic_length(self) -> bool: ...
    @property
    def fields(self) -> Sequence[CsrFieldLike]: ...
    @property
    def value(self) -> int | None: ...
    @property
    def address(self) -> int: ...


@runtime_checkable
class SymbolTableLike(Protocol):
    """Minimal structural symbol table interface that ``FunctionType`` needs.

    Kept here (rather than importing ``udb.idl.symbols``) so ``types.py``
    has no dependency direction on ``symbols.py``; ``symbols.SymbolTable``
    satisfies this protocol structurally.
    """

    @property
    def levels(self) -> int: ...
    @property
    def name(self) -> str: ...
    @property
    def mxlen(self) -> int | None: ...
    def global_clone(self) -> SymbolTableLike: ...
    def push(self, ast: object) -> None: ...
    def pop(self) -> None: ...
    def release(self) -> None: ...
    def add(self, name: str, value: object) -> None: ...


@runtime_checkable
class RvalueLike(Protocol):
    """Structural counterpart of an IDL ``Rvalue`` AST node (an argument expression)."""

    def value(self, symtab: SymbolTableLike) -> object: ...


@runtime_checkable
class FunctionCallLike(Protocol):
    """Structural counterpart of ``FunctionCallExpressionAst`` (only what ``FunctionType`` needs)."""

    def type_error(self, reason: str) -> NoReturn: ...


@runtime_checkable
class FunctionBodyLike(Protocol):
    """Structural counterpart of ``FunctionBodyAst`` (only what ``FunctionType`` needs)."""

    def return_value(self, symtab: SymbolTableLike) -> object: ...


@runtime_checkable
class FunctionDefinitionLike(Protocol):
    """Structural interface of a function definition (only what ``FunctionType`` needs).

    ``builtin``/``generated``/``external`` are properties, matching
    ``FunctionDef``'s properties in ``ast/_functions.py`` and
    the semantic test adapter, which reads them without calling them.
    """

    @property
    def argument_nodes(self) -> Sequence[object]: ...
    @property
    def builtin(self) -> bool: ...
    @property
    def generated(self) -> bool: ...
    @property
    def external(self) -> bool: ...
    def num_args(self) -> int: ...
    def semantic_arguments(self, symtab: SymbolTableLike) -> Sequence[tuple[Type, str]]: ...
    def return_type(self, symtab: SymbolTableLike) -> Type: ...
    @property
    def body(self) -> FunctionBodyLike: ...


def _dedupe_qualifiers(qualifiers: Sequence[Qualifier]) -> tuple[Qualifier, ...]:
    seen: set[Qualifier] = set()
    ordered: list[Qualifier] = []
    for qualifier in qualifiers:
        if not isinstance(qualifier, Qualifier):
            raise IdlInternalError(f"Invalid qualifier {qualifier!r}")
        if qualifier not in seen:
            seen.add(qualifier)
            ordered.append(qualifier)
    return tuple(ordered)


def _type_from_kind(kind: TypeKind) -> Type:
    """Build a placeholder ``Type`` from a bare ``TypeKind``.

    Used by :meth:`Type.equal_to`, :meth:`Type.comparable_to`, and
    :meth:`Type.convertable_to` to convert a bare-kind argument into a real
    ``Type`` instance. This works for any kind the constructor can build
    without further data (``BOOLEAN``, ``VOID``, ``DONTCARE``, ``STRING``,
    ``ENUM_REF``, ``STRUCT``, ``BITFIELD``). ``BITS`` gets
    ``width=WIDTH_UNKNOWN`` (a legal placeholder width), because every branch
    that dispatches on a bare ``bits`` kind only reads ``rhs.kind``. Other
    kinds (``ENUM``, ``ARRAY``, ``TUPLE``, ``CSR``, ``FUNCTION``) raise
    :class:`IdlInternalError`.
    """
    if kind is TypeKind.BITS:
        return Type(TypeKind.BITS, width=WIDTH_UNKNOWN)
    return Type(kind)


class Type:
    """An IDL type. Immutable: there are no public mutators.

    See the module docstring for design notes.
    """

    __slots__ = (
        "_csr",
        "_enum_class",
        "_sub_type",
        "_tuple_types",
        "_width",
        "kind",
        "max_width",
        "qualifiers",
        "raw_name",
        "width_ast",
    )

    def __init__(
        self,
        kind: TypeKind,
        *,
        qualifiers: Sequence[Qualifier] = (),
        width: Width | None = None,
        width_ast: WidthExpression | None = None,
        max_width: int | None = None,
        sub_type: Type | None = None,
        name: str | None = None,
        tuple_types: Sequence[Type] | None = None,
        enum_class: EnumerationType | None = None,
        csr: CsrLike | None = None,
    ) -> None:
        if not isinstance(kind, TypeKind):
            raise IdlInternalError(f"Invalid kind {kind!r}")
        if kind is TypeKind.FUNCTION and not isinstance(self, FunctionType):
            raise IdlInternalError("Should be a FunctionType")
        if kind is TypeKind.TUPLE and tuple_types is None:
            raise IdlInternalError("Tuples need a type list")
        if kind is TypeKind.BITS:
            if width is None:
                raise IdlInternalError("Bits type must have width")
            if width != WIDTH_UNKNOWN and not (isinstance(width, int) and width > 0):
                raise IdlInternalError(f"Bits type must have positive width (has {width})")
        if kind is TypeKind.ENUM and width is None:
            raise IdlInternalError("Enum type must have width")
        if kind is TypeKind.ARRAY and width != 0 and sub_type is None:
            raise IdlInternalError("Array must have a subtype")
        if kind is TypeKind.CSR:
            if csr is None:
                raise IdlInternalError("CSR type must have a csr argument")
            if width is None:
                raise IdlInternalError("CSR types must have a width")

        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "qualifiers", _dedupe_qualifiers(qualifiers))
        object.__setattr__(self, "_width", width)
        object.__setattr__(self, "width_ast", width_ast)
        object.__setattr__(self, "max_width", max_width)
        object.__setattr__(self, "_sub_type", sub_type)
        object.__setattr__(self, "raw_name", name)
        object.__setattr__(
            self, "_tuple_types", None if tuple_types is None else tuple(tuple_types)
        )
        object.__setattr__(self, "_enum_class", enum_class)
        object.__setattr__(self, "_csr", csr)

    # -- immutability -----------------------------------------------------

    def __setattr__(self, name: str, value: object) -> None:
        raise IdlInternalError(f"Type is immutable; cannot set {name!r}")

    def __delattr__(self, name: str) -> None:
        raise IdlInternalError(f"Type is immutable; cannot delete {name!r}")

    def __getstate__(self) -> dict[str, object]:
        state: dict[str, object] = {}
        for klass in type(self).__mro__:
            for slot in getattr(klass, "__slots__", ()):
                state[slot] = getattr(self, slot)
        return state

    def __setstate__(self, state: Mapping[str, object]) -> None:
        for key, value in state.items():
            object.__setattr__(self, key, value)

    def _replace(self, **changes: object) -> Type:
        """Return a shallow copy of ``self`` with ``changes`` applied.

        Used to implement the value-returning qualifier mutators. Works
        uniformly across every subclass because it copies via
        ``__getstate__``/``__setstate__`` rather than re-invoking any
        subclass's positional ``__init__``.
        """

        new = copy.copy(self)
        for key, value in changes.items():
            object.__setattr__(new, key, value)
        return new

    # -- "must be set" accessors ---------------------------------------------

    @property
    def width(self) -> Width:
        if self._width is None:
            raise IdlInternalError("width is not set on this Type", node=self)
        return self._width

    @property
    def sub_type(self) -> Type:
        if self._sub_type is None:
            raise IdlInternalError("sub_type is not set on this Type", node=self)
        return self._sub_type

    @property
    def tuple_types(self) -> tuple[Type, ...]:
        if self._tuple_types is None:
            raise IdlInternalError("tuple_types is not set on this Type", node=self)
        return self._tuple_types

    @property
    def enum_class(self) -> EnumerationType:
        if self._enum_class is None:
            raise IdlInternalError("enum_class is not set on this Type", node=self)
        return self._enum_class

    # -- predicates ---------------------------------------------------------

    @property
    def is_integral(self) -> bool:
        """True for any type generally treated as a scalar integer."""

        return self.kind is TypeKind.BITS

    @property
    def is_runtime(self) -> bool:
        """True if this type's value can only be known at runtime."""

        if self.kind is TypeKind.ARRAY:
            return self.sub_type.is_runtime
        return self.kind is TypeKind.BITS and not isinstance(self._width, int)

    @property
    def is_array(self) -> bool:
        return self.kind is TypeKind.ARRAY

    @property
    def is_const(self) -> bool:
        return Qualifier.CONST in self.qualifiers

    @property
    def is_mutable(self) -> bool:
        return not self.is_const

    @property
    def is_signed(self) -> bool:
        return Qualifier.SIGNED in self.qualifiers

    @property
    def is_global(self) -> bool:
        return Qualifier.GLOBAL in self.qualifiers

    @property
    def is_known(self) -> bool:
        return Qualifier.KNOWN in self.qualifiers

    # -- default value --------------------------------------------------

    def default(self) -> object:
        """The default (zero) value of this type.

        An array default calls ``sub_type.default()`` once per element, so
        the elements are independent values.
        """

        match self.kind:
            case TypeKind.BITS | TypeKind.BITFIELD:
                return 0
            case TypeKind.BOOLEAN:
                return False
            case TypeKind.ARRAY:
                if self._width == WIDTH_UNKNOWN:
                    return []
                assert isinstance(self._width, int)
                return [self.sub_type.default() for _ in range(self._width)]
            case TypeKind.STRING:
                return ""
            case TypeKind.ENUM_REF:
                return min(self.enum_class.element_values)
            case TypeKind.ENUM:
                raise IdlInternalError("?")
            case _:
                raise IdlInternalError(f"No default for {self.kind}")

    # -- names and rendering ------------------------------------------------

    @property
    def name(self) -> str:
        """Dispatching name accessor (see design note 2 above)."""

        match self.kind:
            case TypeKind.BITS:
                return f"Bits<{self.width}>"
            case TypeKind.ENUM | TypeKind.BITFIELD | TypeKind.FUNCTION:
                if self.raw_name is None:
                    raise IdlInternalError(f"name is not set for {self.kind}", node=self)
                return self.raw_name
            case TypeKind.CSR:
                if self._csr is None:
                    raise IdlInternalError("csr is not set on this Type", node=self)
                return self._csr.name
            case TypeKind.ENUM_REF:
                return self.enum_class.name
            case _:
                raise IdlInternalError(str(self.kind))

    def to_idl(self) -> str:
        """Render valid IDL source for this type."""

        match self.kind:
            case TypeKind.BITS:
                if self._width == WIDTH_UNKNOWN:
                    raise IdlInternalError("Cannot generate an IDL type with an unknown width")
                if self.is_signed:
                    raise IdlInternalError("Cannot directly represent a signed bits")
                return f"Bits<{self._width}>"
            case TypeKind.STRING:
                return "String"
            case TypeKind.BOOLEAN:
                return "Boolean"
            case _:
                raise IdlInternalError("TODO")

    def __str__(self) -> str:
        prefix = "" if not self.qualifiers else f"{' '.join(q.value for q in self.qualifiers)} "
        match self.kind:
            case TypeKind.BITS:
                body = f"Bits<{self._width}>"
            case TypeKind.ENUM:
                body = f"enum definition {self.raw_name}"
            case TypeKind.BOOLEAN:
                body = "Boolean"
            case TypeKind.ENUM_REF:
                body = f"enum {self.enum_class.name}"
            case TypeKind.TUPLE:
                body = f"({','.join(str(t) for t in self.tuple_types)})"
            case TypeKind.BITFIELD:
                body = f"bitfield {self.raw_name}"
            case TypeKind.ARRAY:
                body = f"array of {self.sub_type}"
            case TypeKind.CSR:
                body = f"CSR[{self._csr.name if self._csr is not None else '?'}]"
            case TypeKind.VOID:
                body = "void"
            case TypeKind.STRING:
                body = "string"
            case TypeKind.STRUCT:
                # Only valid for a `StructType` instance.
                body = f"struct {self.type_name}"  # type: ignore[attr-defined]
            case TypeKind.FUNCTION:
                body = f"function {self.name}"
            case _:
                raise IdlInternalError(str(self.kind))
        return prefix + body

    def fully_qualified_name(self) -> str:
        """Alias of ``__str__``."""

        return str(self)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self}>"

    # -- equality (see design note 4 above) ----------------------------------

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Type):
            return NotImplemented
        if other.kind is TypeKind.BITS:
            return self.kind is TypeKind.BITS and self.width == other.width
        if other.kind is TypeKind.ENUM_REF:
            return self.kind is TypeKind.ENUM_REF and self.enum_class.name == other.name
        raise IdlInternalError(f"TODO: Type == for {other.kind}")

    def __hash__(self) -> int:
        # Deliberately identity-based.
        return object.__hash__(self)

    def equal_to(self, other: Type | TypeKind) -> bool:
        """True if identical to ``other``, excluding qualifiers."""

        rhs = _type_from_kind(other) if isinstance(other, TypeKind) else other
        match self.kind:
            case TypeKind.BOOLEAN:
                return rhs.kind is TypeKind.BOOLEAN
            case TypeKind.ENUM_REF:
                return rhs.kind is TypeKind.ENUM_REF and rhs.name == self.enum_class.name
            case TypeKind.DONTCARE:
                return True
            case TypeKind.BITS:
                return rhs.kind is TypeKind.BITS and rhs.width == self._width
            case TypeKind.STRING:
                return rhs.kind is TypeKind.STRING and rhs.width == self._width
            case TypeKind.ARRAY:
                return rhs.kind is TypeKind.ARRAY and rhs.sub_type.equal_to(self.sub_type)
            case TypeKind.STRUCT:
                return rhs.kind is TypeKind.STRUCT and rhs.type_name == self.type_name  # type: ignore[attr-defined]
            case _:
                raise IdlInternalError(f"unimplemented type {self.kind!r}")

    def comparable_to(self, other: Type | TypeKind) -> bool:
        """True if ``other`` can be compared (``>=``, ``<``, ...) to ``self``."""

        rhs = _type_from_kind(other) if isinstance(other, TypeKind) else other
        match self.kind:
            case TypeKind.BOOLEAN:
                return rhs.kind is TypeKind.BOOLEAN
            case TypeKind.ENUM_REF:
                return (
                    rhs.kind is TypeKind.ENUM_REF and rhs.enum_class.name == self.enum_class.name
                ) or (rhs.kind is TypeKind.ENUM and rhs.name == self.enum_class.name)
            case TypeKind.BITS:
                return rhs.convertable_to(self) and (self.is_signed == rhs.is_signed)
            case TypeKind.ENUM:
                return rhs.convertable_to(TypeKind.BITS)
            case TypeKind.FUNCTION:
                return False
            case TypeKind.CSR:
                # `Csr` has no `width`; use `max_length`.
                if rhs.kind is TypeKind.CSR:
                    return rhs.csr.name == self.csr.name or rhs.convertable_to(  # type: ignore[attr-defined]
                        Type(TypeKind.BITS, width=rhs.csr.max_length)  # type: ignore[attr-defined]
                    )
                return rhs.convertable_to(Type(TypeKind.BITS, width=self.width))
            case TypeKind.STRING:
                return rhs.kind is TypeKind.STRING
            case _:
                raise IdlInternalError(f"unimplemented {self.kind!r}")

    def convertable_to(self, other: Type | TypeKind) -> bool:
        """True if ``self`` can be converted to ``other``."""

        rhs = _type_from_kind(other) if isinstance(other, TypeKind) else other
        match self.kind:
            case TypeKind.BOOLEAN:
                return rhs.kind is TypeKind.BOOLEAN
            case TypeKind.ENUM_REF:
                return (rhs.kind is TypeKind.ENUM and rhs.name == self.enum_class.name) or (
                    rhs.kind is TypeKind.ENUM_REF and rhs.enum_class.name == self.enum_class.name
                )
            case TypeKind.DONTCARE:
                return True
            case TypeKind.BITS:
                if rhs.kind is TypeKind.ENUM_REF:
                    warnings.warn("You seem to be missing an $enum cast", stacklevel=2)
                    return False
                return rhs.kind in (TypeKind.BITS, TypeKind.BITFIELD)
            case TypeKind.ENUM:
                if rhs.kind is TypeKind.BITS:
                    return False
                if rhs.kind is TypeKind.ENUM:
                    return rhs.enum_class == self.enum_class
                return False
            case TypeKind.TUPLE:
                self_types = self.tuple_types
                if rhs.kind is TypeKind.TUPLE and len(self_types) == len(rhs.tuple_types):
                    return all(
                        self_types[i].convertable_to(rhs.tuple_types[i])
                        for i in range(len(self_types))
                    )
                return False
            case TypeKind.CSR:
                return (
                    rhs.kind is TypeKind.CSR and rhs.csr.name == self.csr.name
                ) or rhs.convertable_to(  # type: ignore[attr-defined]
                    Type(TypeKind.BITS, width=self.width)
                )
            case TypeKind.BITFIELD:
                if rhs.kind is TypeKind.BITFIELD and self.name == rhs.name:
                    return True
                # Be strict with bitfields -- only accept integrals that are exact-width Bits types.
                return rhs.kind is TypeKind.BITS and rhs.width == self._width
            case TypeKind.ARRAY:
                return (
                    rhs.kind is TypeKind.ARRAY
                    and rhs.sub_type.convertable_to(self.sub_type)
                    and rhs.width == self._width
                )
            case TypeKind.STRING:
                return rhs.kind is TypeKind.STRING
            case TypeKind.VOID:
                return rhs.kind is TypeKind.VOID
            case TypeKind.STRUCT:
                return rhs.kind is TypeKind.STRUCT and rhs.name == self.type_name  # type: ignore[attr-defined]
            case _:
                raise IdlInternalError(f"unimplemented type {self.kind!r}")

    def ary_type(self) -> Type:
        """Given an N-dimensional array type, return the primitive element type."""

        current: Type = self
        while current.sub_type.kind is TypeKind.ARRAY:
            current = current.sub_type
        return current.sub_type

    # -- qualifier mutators (value-returning; see design note 1 above) ------

    def qualify(self, qualifier: Qualifier) -> Type:
        if qualifier in self.qualifiers:
            return self
        return self._replace(qualifiers=(*self.qualifiers, qualifier))

    def make_const(self) -> Type:
        return self.qualify(Qualifier.CONST)

    def make_signed(self) -> Type:
        return self.qualify(Qualifier.SIGNED)

    def make_global(self) -> Type:
        return self.qualify(Qualifier.GLOBAL)

    def make_known(self) -> Type:
        return self.qualify(Qualifier.KNOWN)

    # -- JSON Schema conversion ----------------------------------------------

    @classmethod
    def from_json_schema(cls, schema: Mapping[str, Any]) -> Type | None:
        """The ``Type`` of a value described by JSON Schema ``schema`` (``Type.from_json_schema``)."""

        hsh = dict(schema)
        if "type" in hsh:
            match hsh["type"]:
                case "boolean" | "integer" | "string":
                    return _from_json_schema_scalar_type(hsh)
                case "array":
                    return _from_json_schema_array_type(hsh)
                case _:
                    raise IdlInternalError("unexpected")
        return _from_json_schema_scalar_type(hsh)


def _unsigned_bits_needed(value: int) -> int:
    if value < 0:
        raise IdlInternalError("unsigned JSON schema integer cannot be negative")
    return 1 if value == 0 else value.bit_length()


def _from_json_schema_scalar_type(schema: Mapping[str, Any]) -> Type | None:
    if "type" in schema:
        match schema["type"]:
            case "boolean":
                return Type(TypeKind.BOOLEAN)
            case "integer":
                if "enum" in schema:
                    width = max(_unsigned_bits_needed(e) for e in schema["enum"])
                elif "maximum" in schema:
                    width = _unsigned_bits_needed(schema["maximum"])
                else:
                    width = 128
                return Type(TypeKind.BITS, width=width)
            case "string":
                if "enum" in schema:
                    width = max(len(e) for e in schema["enum"])
                else:
                    width = 4096
                return Type(TypeKind.STRING, width=width)
            case _:
                raise IdlInternalError("Unhandled JSON schema type")
    if "const" in schema:
        const = schema["const"]
        if isinstance(const, bool):
            return Type(TypeKind.BOOLEAN)
        if isinstance(const, int):
            return Type(TypeKind.BITS, width=_unsigned_bits_needed(const))
        if isinstance(const, str):
            return Type(TypeKind.STRING, width=len(const))
        raise IdlInternalError("Unhandled const type")
    if "enum" in schema:
        values = schema["enum"]
        first = values[0]
        if not all(isinstance(v, type(first)) for v in values):
            raise IdlInternalError("Mixed types in enum")
        if isinstance(first, bool):
            return Type(TypeKind.BOOLEAN)
        if isinstance(first, int):
            return Type(TypeKind.BITS, width=max(_unsigned_bits_needed(e) for e in values))
        if isinstance(first, str):
            return Type(TypeKind.STRING, width=max(len(e) for e in values))
        raise IdlInternalError("unhandled enum type")
    if "allOf" in schema:
        subschema_types = [
            t for t in (_from_json_schema_scalar_type(s) for s in schema["allOf"]) if t is not None
        ]
        if not subschema_types:
            raise IdlInternalError("No subschema has a defined type")
        first_kind = subschema_types[0].kind
        if first_kind is TypeKind.STRING:
            if not all(t.kind is TypeKind.STRING for t in subschema_types[1:]):
                raise IdlInternalError("Subschema types do not agree")
            return subschema_types[0]
        if first_kind is TypeKind.BOOLEAN:
            if not all(t.kind is TypeKind.BOOLEAN for t in subschema_types[1:]):
                raise IdlInternalError("Subschema types do not agree")
            return subschema_types[0]
        if first_kind is TypeKind.BITS:
            if not all(t.kind is TypeKind.BITS for t in subschema_types[1:]):
                raise IdlInternalError("Subschema types do not agree")
            unknown_width_type = next(
                (t for t in subschema_types if t.width == WIDTH_UNKNOWN), None
            )
            if unknown_width_type is not None:
                return unknown_width_type
            return max(subschema_types, key=lambda t: t.width)
        raise IdlInternalError("unhandled subschema type")
    if "$ref" in schema:
        ref = schema["$ref"]
        if ref == "schema_defs.json#/$defs/uint32":
            return Type(TypeKind.BITS, width=32)
        if ref == "schema_defs.json#/$defs/uint64":
            return Type(TypeKind.BITS, width=64)
        raise IdlInternalError(f"unhandled ref: {ref}")
    if "not" in schema:
        return None
    raise IdlInternalError(f"unhandled scalar schema:\n{schema}")


def _merge_json_schema_scalar_types(types: Sequence[Type]) -> Type:
    if not types:
        raise IdlInternalError("No scalar types")
    kind = types[0].kind
    if not all(t.kind is kind for t in types):
        raise IdlInternalError("Schema error: Array elements must be the same type")
    if kind is TypeKind.BITS:
        unknown_width_type = next((t for t in types if t.width == WIDTH_UNKNOWN), None)
        if unknown_width_type is not None:
            return unknown_width_type
        return Type(TypeKind.BITS, width=max(t.width for t in types))
    first = types[0]
    if not all(first.equal_to(t) for t in types):
        raise IdlInternalError("Schema error: Array elements must be the same type")
    return first


def _from_json_schema_array_type(schema: Mapping[str, Any]) -> Type:
    width: Width
    if (
        "minItems" not in schema
        or "maxItems" not in schema
        or schema["minItems"] != schema["maxItems"]
    ):
        width = WIDTH_UNKNOWN
    else:
        width = schema["minItems"]

    items = schema["items"]
    if isinstance(items, Mapping):
        return Type(TypeKind.ARRAY, width=width, sub_type=Type.from_json_schema(items))
    if not isinstance(items, Sequence):
        raise IdlInternalError(f"unexpected {schema}")

    item_types = [_from_json_schema_scalar_type(item) for item in items]
    if "additionalItems" in schema:
        item_types.append(_from_json_schema_scalar_type(schema["additionalItems"]))
    sub_type = _merge_json_schema_scalar_types([t for t in item_types if t is not None])
    return Type(TypeKind.ARRAY, width=width, sub_type=sub_type)


class StructType(Type):
    """A structure type."""

    __slots__ = ("member_names", "member_types", "type_name")

    def __init__(
        self, type_name: str, member_types: Sequence[Type], member_names: Sequence[str]
    ) -> None:
        super().__init__(TypeKind.STRUCT)
        object.__setattr__(self, "type_name", type_name)
        object.__setattr__(self, "member_types", tuple(member_types))
        object.__setattr__(self, "member_names", tuple(member_names))

    @property
    def name(self) -> str:  # type: ignore[override]
        return self.type_name

    def default(self) -> dict[str, object]:  # type: ignore[override]
        return {
            member_name: member_type.default()
            for member_name, member_type in zip(self.member_names, self.member_types, strict=True)
        }

    def has_member(self, name: str) -> bool:
        return name in self.member_names

    def member_type(self, member_name: str) -> Type:
        try:
            index = self.member_names.index(member_name)
        except ValueError:
            raise IdlInternalError(f"No member named {member_name!r}") from None
        return self.member_types[index]

    @property
    def is_runtime(self) -> bool:  # type: ignore[override]
        """Whether this struct has any member whose type depends on a runtime parameter."""

        return any(member_type.is_runtime for member_type in self.member_types)


class EnumerationType(Type):
    """An enumeration class type."""

    __slots__ = ("_builtin", "element_names", "element_values", "ref_type")

    def __init__(
        self,
        type_name: str,
        element_names: Sequence[str],
        element_values: Sequence[int],
        *,
        builtin: bool = False,
    ) -> None:
        if len(element_names) != len(element_values):
            raise IdlInternalError("names and values aren't the same size")
        width = max(element_values).bit_length() if element_values else 0
        if width == 0:
            width = 1  # can happen if only enum member has value 0
        super().__init__(TypeKind.ENUM, width=width, name=type_name)
        object.__setattr__(self, "element_names", tuple(element_names))
        object.__setattr__(self, "element_values", tuple(element_values))
        object.__setattr__(self, "_builtin", bool(builtin))
        object.__setattr__(self, "ref_type", Type(TypeKind.ENUM_REF, enum_class=self))

    @property
    def is_builtin(self) -> bool:
        return self._builtin

    def value(self, element_name: str) -> int | None:
        try:
            index = self.element_names.index(element_name)
        except ValueError:
            return None
        return self.element_values[index]

    def element_name(self, element_value: int) -> str | None:
        try:
            index = self.element_values.index(element_value)
        except ValueError:
            raise IdlInternalError(f"? {element_value}") from None
        return self.element_names[index]


class BitfieldType(Type):
    """A bitfield type."""

    __slots__ = ("_field_names", "_field_ranges")

    def __init__(
        self,
        type_name: str,
        width: int,
        field_names: Sequence[str],
        field_ranges: Sequence[range],
    ) -> None:
        if len(field_names) != len(field_ranges):
            raise IdlInternalError("unexpected")
        super().__init__(TypeKind.BITFIELD, name=type_name, width=width)
        object.__setattr__(self, "_field_names", tuple(field_names))
        object.__setattr__(self, "_field_ranges", tuple(field_ranges))

    @property
    def width(self) -> int:  # type: ignore[override]
        return sum(len(field_range) for field_range in self._field_ranges)

    def range(self, field_name: str) -> range:
        try:
            index = self._field_names.index(field_name)
        except ValueError:
            raise IdlInternalError(f"Could not find {field_name} in {self.raw_name}") from None
        return self._field_ranges[index]

    @property
    def field_names(self) -> tuple[str, ...]:
        return self._field_names


class CsrType(Type):
    """A CSR register type."""

    __slots__ = ()

    def __init__(self, csr: CsrLike, *, qualifiers: Sequence[Qualifier] = ()) -> None:
        super().__init__(
            TypeKind.CSR, name=csr.name, csr=csr, width=csr.max_length, qualifiers=qualifiers
        )

    @property
    def csr(self) -> CsrLike:
        if self._csr is None:
            raise IdlInternalError("csr is not set on this Type", node=self)
        return self._csr

    @property
    def fields(self) -> Sequence[CsrFieldLike]:
        if self._csr == WIDTH_UNKNOWN:
            raise IdlInternalError("fields are unknown")
        return self.csr.fields


class FunctionType(Type):
    """A function type.

    Behavioral methods (``return_type``, ``return_value``, ``argument_type``,
    ``argument_name``, ``apply_arguments``, ``argument_values``) need a live
    ``SymbolTableLike`` and evaluate AST argument nodes, so they raise
    ``IdlValueUnknown`` when a value is not known; see ``errors.py``.
    """

    __slots__ = ("_symtab", "func_def_ast")

    def __init__(
        self, func_name: str, func_def_ast: FunctionDefinitionLike, symtab: SymbolTableLike
    ) -> None:
        super().__init__(TypeKind.FUNCTION, name=func_name)
        if symtab.levels != 1:
            raise IdlInternalError("symtab should be at level 1")
        object.__setattr__(self, "func_def_ast", func_def_ast)
        object.__setattr__(self, "_symtab", symtab)

    def bound_to(self, symtab: SymbolTableLike) -> FunctionType:
        """Return this signature bound to another table's global context."""
        result = object.__new__(FunctionType)
        for slot in _FUNCTION_TYPE_SLOTS:
            object.__setattr__(result, slot, getattr(self, slot))
        object.__setattr__(result, "_symtab", symtab)
        return result

    @property
    def argument_nodes(self) -> Sequence[object]:
        return self.func_def_ast.argument_nodes

    @property
    def is_builtin(self) -> bool:
        return self.func_def_ast.builtin

    @property
    def is_generated(self) -> bool:
        return self.func_def_ast.generated

    @property
    def is_external(self) -> bool:
        return self.func_def_ast.external

    @property
    def num_args(self) -> int:
        return self.func_def_ast.num_args()

    def apply_arguments(
        self,
        symtab: SymbolTableLike,
        argument_nodes: Sequence[RvalueLike],
        call_site_symtab: SymbolTableLike,
        func_call_ast: FunctionCallLike,
    ) -> list[object]:
        """Bind each argument as a ``Var`` in ``symtab``; return the argument values.

        A missing (compile-time-unknown) value is recorded as the string
        ``"unknown"``.
        """

        return [
            value if known else "unknown"
            for known, value in self._bind_arguments(
                symtab, argument_nodes, call_site_symtab, func_call_ast
            )
        ]

    def _bind_arguments(
        self,
        symtab: SymbolTableLike,
        argument_nodes: Sequence[RvalueLike],
        call_site_symtab: SymbolTableLike,
        func_call_ast: FunctionCallLike,
    ) -> list[tuple[bool, object]]:
        from udb.idl.errors import IdlValueUnknown
        from udb.idl.symbols import Var  # local import: symbols.py imports types.py

        values: list[tuple[bool, object]] = []
        for index in range(self.num_args):
            if index >= len(argument_nodes):
                func_call_ast.type_error(f"Missing argument {index}")
            atype, aname = self.func_def_ast.semantic_arguments(symtab)[index]
            try:
                value = argument_nodes[index].value(call_site_symtab)
                symtab.add(aname, Var(aname, atype, value))
                values.append((True, value))
            except IdlValueUnknown:
                symtab.add(aname, Var(aname, atype))
                values.append((False, None))
        return values

    def argument_values(
        self,
        symtab: SymbolTableLike,
        argument_nodes: Sequence[RvalueLike],
        call_site_symtab: SymbolTableLike,
        func_call_ast: FunctionCallLike,
    ) -> list[object] | None:
        """Return every argument's compile-time value, or ``None`` if any is unknown."""

        from udb.idl.errors import IdlValueUnknown

        values: list[object] = []
        arguments = self.func_def_ast.semantic_arguments(symtab)
        for index in range(len(arguments)):
            if index >= len(argument_nodes):
                func_call_ast.type_error(f"Missing argument {index}")
            try:
                values.append(argument_nodes[index].value(call_site_symtab))
            except IdlValueUnknown:
                return None
        return values

    def return_type(
        self,
        argument_nodes: Sequence[RvalueLike],
        func_call_ast: FunctionCallLike,
        call_site_symtab: SymbolTableLike,
    ) -> Type:
        symtab = self._symtab.global_clone()
        symtab.push(func_call_ast)
        try:
            self.apply_arguments(symtab, argument_nodes, call_site_symtab, func_call_ast)
            rtype = self.func_def_ast.return_type(symtab)
        finally:
            symtab.pop()
            symtab.release()
        return rtype

    def return_value(
        self,
        argument_nodes: Sequence[RvalueLike],
        call_site_symtab: SymbolTableLike,
        func_call_ast: FunctionCallLike,
    ) -> object:
        from udb.idl.ast._effects import mutated_parameters
        from udb.idl.errors import IdlValueUnknown
        from udb.idl.symbols import binding_state, value_key

        symtab = self._symtab.global_clone()
        symtab.push(func_call_ast)
        arguments = self._bind_arguments(symtab, argument_nodes, call_site_symtab, func_call_ast)
        # The result depends only on this definition, the bound global state and
        # the argument values, so repeated evaluations share one result.
        cache = key = None
        state_key = getattr(self._symtab, "global_state_key", None)
        node_cache = getattr(self.func_def_ast, "_cache", None)
        if (
            state_key is not None
            and isinstance(node_cache, dict)
            and not mutated_parameters(self.func_def_ast, self._symtab)
        ):
            try:
                key = (
                    state_key(binding_state),
                    tuple(value_key(value) if known else () for known, value in arguments),
                )
                cache = node_cache.setdefault("return_values", {})
                cached = cache.get(key)
            except TypeError:
                cache = None
            else:
                if cached is not None:
                    symtab.pop()
                    symtab.release()
                    ok, result = cached
                    if not ok:
                        raise result.with_traceback(None)
                    return copy.deepcopy(result) if isinstance(result, (list, dict)) else result
        try:
            value = self.func_def_ast.body.return_value(symtab)
        except IdlValueUnknown as error:
            if cache is not None:
                cache[key] = (False, error)
            raise
        finally:
            symtab.pop()
            symtab.release()
        if cache is not None:
            cache[key] = (
                True,
                copy.deepcopy(value) if isinstance(value, (list, dict)) else value,
            )
        return value

    def argument_type(
        self,
        index: int,
        argument_nodes: Sequence[RvalueLike],
        call_site_symtab: SymbolTableLike,
        func_call_ast: FunctionCallLike,
    ) -> Type | None:
        if index >= self.func_def_ast.num_args():
            return None
        from udb.idl.errors import IdlValueUnknown
        from udb.idl.symbols import Var

        symtab = self._symtab.global_clone()
        symtab.push(func_call_ast)
        try:
            for preceding in range(index):
                atype, name = self.func_def_ast.semantic_arguments(symtab)[preceding]
                try:
                    value = argument_nodes[preceding].value(call_site_symtab)
                except IdlValueUnknown:
                    value = None
                symtab.add(name, Var(name, atype, value))
            return self.func_def_ast.semantic_arguments(symtab)[index][0]
        finally:
            symtab.pop()
            symtab.release()

    def argument_name(self, index: int, func_call_ast: FunctionCallLike) -> str | None:
        if index >= self.func_def_ast.num_args():
            return None
        symtab = self._symtab.global_clone()
        symtab.push(func_call_ast)
        try:
            arguments = self.func_def_ast.semantic_arguments(symtab)
        finally:
            symtab.pop()
            symtab.release()
        return arguments[index][1]

    @property
    def body(self) -> FunctionBodyLike:
        return self.func_def_ast.body


_FUNCTION_TYPE_SLOTS = tuple(
    slot for klass in FunctionType.__mro__ for slot in getattr(klass, "__slots__", ())
)


class RegFileElementType(Type):
    """The type of one element in a named register file (e.g. ``F``, ``V``, ``X``).

    ``symbols.SymbolTable`` uses it to construct the register-file element
    and array globals.
    """

    __slots__ = ("register_file_name",)

    def __init__(self, name: str, width: int, *, max_width: int | None = None) -> None:
        super().__init__(
            TypeKind.BITS, width=width, max_width=max_width if max_width is not None else width
        )
        object.__setattr__(self, "register_file_name", name)

    @property
    def name(self) -> str:  # type: ignore[override]
        return self.register_file_name

    def __str__(self) -> str:
        return f"{self.register_file_name}Reg"


class XregType(RegFileElementType):
    """``XReg`` is really a ``Bits<>`` type; kept as a named alias for backwards compatibility."""

    __slots__ = ()

    def __init__(self, xlen: int) -> None:
        super().__init__("X", xlen, max_width=64)


# Pre-defined common types. These are unqualified: e.g. ``(8'hff)[0]``'s type is
# ``"Bits<1>"``, not ``"known Bits<1>"``.
BITS1_TYPE = Type(TypeKind.BITS, width=1)
BITS32_TYPE = Type(TypeKind.BITS, width=32)
BITS64_TYPE = Type(TypeKind.BITS, width=64)
#: Structurally identical to ``BITS1_TYPE`` (an unqualified 1-bit type). The separate name
#: shows intent at call sites.
POSSIBLY_UNKNOWN_BITS1_TYPE = Type(TypeKind.BITS, width=1)
BITS_UNKNOWN_TYPE = Type(TypeKind.BITS, width=WIDTH_UNKNOWN)
CONST_BITS_UNKNOWN_TYPE = Type(TypeKind.BITS, width=WIDTH_UNKNOWN, qualifiers=(Qualifier.CONST,))
CONST_BOOL_TYPE = Type(TypeKind.BOOLEAN, qualifiers=(Qualifier.CONST,))
BOOL_TYPE = Type(TypeKind.BOOLEAN)
VOID_TYPE = Type(TypeKind.VOID)
STRING_TYPE = Type(TypeKind.STRING)
