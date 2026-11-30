# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""IDL symbol table.

This module does not import ``udb.idl.parser``, ``udb.idl.ast``, or
``udb.architecture.configured``. The caller supplies architecture data (params, CSRs,
register files, builtin enums and functions, and possible XLENs) through an
:class:`IdlEnvironment` value.

Behavior notes
--------------

1. ``global_clone()`` and ``deep_clone()`` always return a new, independent
   ``SymbolTable``. Clones copy every scope, every mutable ``Var``, nested
   value containers, memo state, and cached parameter mappings. Immutable
   types, source objects, architecture metadata, and callbacks stay shared.
   ``FunctionType`` signatures bind to the global context of the clone.
   ``release()`` does nothing.

2. ``Var`` is mutable, because the compile-time evaluator models assignment
   with ``var.value = new_value``. ``Var.type`` is an immutable
   :class:`~udb.idl.types.Type`, so it is safe to share.

3. ``Var`` uses identity-based ``__eq__`` and ``__hash__``.
   ``snapshot_values()`` and ``restore_values()`` use a list of
   ``(Var, value)`` pairs, so two vars with equal fields cannot collide.

4. The default ``IdlEnvironment.eval_register_length`` does not compile IDL.
   It removes ``return`` and ``;``, then matches an integer literal or
   ``MXLEN``. For other text, it returns the expression string. Callers can
   supply a different callable.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from udb.idl.errors import IdlError, IdlInternalError
from udb.idl.source import IdlSource
from udb.idl.types import (
    BOOL_TYPE,
    CsrLike,
    EnumerationType,
    FunctionType,
    Qualifier,
    RegFileElementType,
    Type,
    TypeKind,
)

__all__ = [
    "BuiltinFunctionCallbacks",
    "DuplicateSymbolError",
    "EnumDef",
    "IdlEnvironment",
    "ImplementedCallback",
    "ImplementedCsrCallback",
    "ImplementedVersionCallback",
    "PossibleXlensCallback",
    "RegisterFileLike",
    "RuntimeParamLike",
    "SchemaLike",
    "SymbolTable",
    "Var",
]


class DuplicateSymbolError(IdlError):
    """Raised by ``add_unique``/``add_above_unique``/``add_at_unique`` on a name collision."""


@runtime_checkable
class SchemaLike(Protocol):
    """Parameter schema interface used by the symbol table."""

    @property
    def max_val_known(self) -> bool: ...
    @property
    def max_val(self) -> int: ...
    @property
    def min_val_known(self) -> bool: ...
    @property
    def min_val(self) -> int: ...
    @property
    def to_idl_type(self) -> Type: ...


@runtime_checkable
class RuntimeParamLike(Protocol):
    """Parameter interface used by the symbol table."""

    @property
    def name(self) -> str: ...
    @property
    def description(self) -> str: ...
    @property
    def schema(self) -> SchemaLike: ...
    @property
    def value_known(self) -> bool: ...
    @property
    def value(self) -> object: ...
    @property
    def idl_type(self) -> Type: ...


@runtime_checkable
class RegisterFileLike(Protocol):
    """Register file interface used by the symbol table.

    The table reads ``rf.name``, ``rf.register_length`` (an IDL function-body
    string like ``"return 64;"``), and ``len(rf.registers)`` (the array width).
    """

    @property
    def name(self) -> str: ...
    @property
    def register_length(self) -> str: ...
    @property
    def registers(self) -> Sequence[object]: ...


class Var:
    """A compile-time variable binding.

    Unlike :class:`~udb.idl.types.Type`, ``Var`` is mutable: ``value`` may be
    reassigned to model IDL compile-time assignment.
    """

    __slots__ = (
        "_const_compatible",
        "decode_var",
        "for_loop_iter",
        "function_name",
        "name",
        "param",
        "type",
        "value",
    )

    def __init__(
        self,
        name: str,
        type_: Type,
        value: object = None,
        *,
        decode_var: bool = False,
        function_name: str | None = None,
        param: bool = False,
        for_loop_iter: bool = False,
    ) -> None:
        if not isinstance(type_, Type):
            raise IdlInternalError(f"Expecting a Type, got {type(type_).__name__}")
        self.name = name
        self.type = type_
        self.value = value
        self.decode_var = decode_var
        self.function_name = function_name
        self.param = param
        self.for_loop_iter = for_loop_iter
        self._const_compatible = True  # until otherwise known

    def const_incompatible(self) -> None:
        """Mark this ``Var`` as no longer usable in a ``const`` context."""
        self._const_compatible = False

    @property
    def const_eval(self) -> bool:
        """Whether this ``Var``'s current value may be used in a ``const`` expression."""
        return self._const_compatible

    @property
    def is_const(self) -> bool:
        """Whether the type of this ``Var`` is ``const``."""
        return self.type.is_const

    @property
    def decode_var_(self) -> bool:
        """Alias of the ``decode_var`` field."""
        return self.decode_var

    @property
    def param_(self) -> bool:
        """Alias of the ``param`` field."""
        return self.param

    @property
    def for_loop_iter_(self) -> bool:
        """Alias of the ``for_loop_iter`` field."""
        return self.for_loop_iter

    def clone(self) -> Var:
        """Return an independent copy of this ``Var``.

        ``self.type`` is immutable, so the copy shares it. ``self.value`` is
        shallow-copied with :func:`copy.copy` when not ``None``.
        ``for_loop_iter`` is not copied to the clone.
        """
        return Var(
            self.name,
            self.type,
            copy.copy(self.value) if self.value is not None else None,
            decode_var=self.decode_var,
            function_name=self.function_name,
            param=self.param,
        )

    def __str__(self) -> str:
        value_str = "NO VALUE" if self.value is None else str(self.value)
        return f"VAR: {self.type} {self.name} {value_str}"

    def __repr__(self) -> str:
        return f"Var({self.name!r}, {self.type!r}, {self.value!r})"


@dataclass(frozen=True, slots=True)
class EnumDef:
    """A builtin enum definition to seed into a :class:`SymbolTable`'s global scope."""

    name: str
    element_values: tuple[int, ...]
    element_names: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "element_values", tuple(self.element_values))
        object.__setattr__(self, "element_names", tuple(self.element_names))
        if len(self.element_values) != len(self.element_names):
            raise IdlInternalError("element_values and element_names are not the same size")


PossibleXlensCallback = Callable[[], Sequence[int]]

ImplementedCallback = Callable[[str], bool | None]

ImplementedVersionCallback = Callable[[str, str], bool | None]

ImplementedCsrCallback = Callable[[int], bool | None]


@dataclass(frozen=True, slots=True)
class BuiltinFunctionCallbacks:
    """Bundles the three "is this implemented" callbacks builtin IDL functions use."""

    implemented: ImplementedCallback
    implemented_version: ImplementedVersionCallback
    implemented_csr: ImplementedCsrCallback


#: Matches an integer-literal register length.
_LITERAL_WIDTH_RE = re.compile(r"\A\d+\Z")
#: Matches an ``MXLEN`` register length.
_MXLEN_WIDTH_RE = re.compile(r"\AMXLEN\Z")


def _default_eval_register_length(idl_body: str, mxlen: int | None) -> int | str:
    """Default ``IdlEnvironment.eval_register_length``: a literal/``MXLEN`` regex heuristic.

    This does not compile IDL. It strips a leading ``return`` and trailing
    ``;``, then recognizes a bare integer literal or the identifier
    ``MXLEN``. Any other text (e.g. a parameter name) is returned
    unevaluated as a string.
    """
    expr = idl_body.strip()
    expr = re.sub(r"\Areturn\s+", "", expr)
    expr = re.sub(r";\Z", "", expr)
    expr = expr.strip()
    if _LITERAL_WIDTH_RE.match(expr):
        return int(expr)
    if _MXLEN_WIDTH_RE.match(expr):
        return mxlen if mxlen is not None else 64
    return expr


@dataclass(frozen=True, slots=True)
class IdlEnvironment:
    """The architecture/config context a :class:`SymbolTable` is built from.

    Holds the params, CSRs, register files, builtin globals, enums, and
    functions, ``mxlen``, and ``possible_xlens``. All fields have defaults,
    so a minimal environment (e.g. for unit tests) needs no arguments.
    """

    mxlen: int | None = None
    possible_xlens_cb: PossibleXlensCallback | None = None
    builtin_global_vars: tuple[Var, ...] = ()
    builtin_enums: tuple[EnumDef, ...] = ()
    builtin_funcs: BuiltinFunctionCallbacks | None = None
    csrs: tuple[CsrLike, ...] = ()
    params: tuple[RuntimeParamLike, ...] = ()
    name: str = ""
    register_files: tuple[RegisterFileLike, ...] = ()
    register_file_max_widths: dict[str, int] = field(default_factory=dict)
    eval_register_length: Callable[[str, int | None], int | str] = _default_eval_register_length

    def __post_init__(self) -> None:
        object.__setattr__(self, "builtin_global_vars", tuple(self.builtin_global_vars))
        object.__setattr__(self, "builtin_enums", tuple(self.builtin_enums))
        object.__setattr__(self, "csrs", tuple(self.csrs))
        object.__setattr__(self, "params", tuple(self.params))
        object.__setattr__(self, "register_files", tuple(self.register_files))


class _Memo:
    """Mutable memoization cache for ``possible_xlens``/``params_hash``."""

    __slots__ = ("params_hash", "possible_xlens")

    def __init__(
        self,
        possible_xlens: tuple[int, ...] | None = None,
        params_hash: dict[str, RuntimeParamLike] | None = None,
    ) -> None:
        self.possible_xlens = possible_xlens
        self.params_hash = params_hash

    def copy(self) -> _Memo:
        """A new ``_Memo`` with the same current values."""
        return _Memo(
            self.possible_xlens, None if self.params_hash is None else dict(self.params_hash)
        )


def _clone_binding(value: object, memo: dict[int, object]) -> object:
    """Copy mutable bindings/containers while retaining immutable semantic objects."""
    if id(value) in memo:
        return memo[id(value)]
    if isinstance(value, (Type, IdlSource)):
        return value
    if isinstance(value, Var):
        result = copy.copy(value)
        memo[id(value)] = result
        result.value = _clone_binding(value.value, memo)
        return result
    if isinstance(value, list):
        result = []
        memo[id(value)] = result
        result.extend(_clone_binding(element, memo) for element in value)
        return result
    if isinstance(value, dict):
        result = {}
        memo[id(value)] = result
        result.update(
            (_clone_binding(key, memo), _clone_binding(element, memo))
            for key, element in value.items()
        )
        return result
    if isinstance(value, tuple):
        result = tuple(_clone_binding(element, memo) for element in value)
        memo[id(value)] = result
        return result
    return copy.deepcopy(value, memo)


def _unchanged(value: object, original: object) -> bool:
    """Whether a binding copied from ``original`` still has identical state."""
    return (
        type(value) is Var
        and type(original) is Var
        and value.value is original.value
        and value.type is original.type
        and value._const_compatible is original._const_compatible
        and value.param is original.param
        and value.decode_var is original.decode_var
        and value.function_name is original.function_name
        and value.for_loop_iter is original.for_loop_iter
        and value.name is original.name
    )


def value_key(value: object) -> Hashable:
    """A hashable key that is equal only for equal compile-time values of the same kinds."""
    if isinstance(value, (list, tuple)):
        return (type(value).__name__, tuple(value_key(item) for item in value))
    if isinstance(value, dict):
        return ("dict", tuple(sorted((key, value_key(item)) for key, item in value.items())))
    return (type(value).__name__, value)


def binding_state(binding: object) -> Hashable:
    """Describe the evaluation-relevant state of a global binding for :meth:`global_state_key`.

    Variables compare by value. Other bindings are shared or rebound copies of
    immutable definitions, so they compare by the identity of that definition.
    """
    if isinstance(binding, Var):
        return ("var", value_key(binding.value))
    definition = getattr(binding, "func_def_ast", None)
    if definition is not None:
        return ("function", id(definition))
    return ("binding", id(binding))


_MISSING = object()


class _GlobalScope:
    """Global bindings that are copied from an immutable base on first access.

    A clone shares its source's frozen ``base`` and copies a binding only
    when it is read or replaced. Each table therefore still owns independent
    mutable ``Var`` objects and ``FunctionType`` bindings bound to itself,
    while cloning costs time proportional to the bindings that differ from
    the base rather than to the size of the global scope.
    """

    __slots__ = ("_base", "_deleted", "_info", "_lazy", "_memo", "_own", "_table")

    def __init__(
        self,
        table: SymbolTable,
        own: dict[str, object] | None = None,
        base: dict[str, object] | None = None,
    ) -> None:
        self._table = table
        self._base: dict[str, object] = {} if base is None else base
        self._own: dict[str, object] = {} if own is None else own
        self._lazy: set[str] = set()
        self._deleted: set[str] = set()
        self._memo: dict[int, object] = {}
        # Derived facts about ``_base``; shared by every scope sharing that base.
        self._info: dict[object, object] = {}

    def _materialize(self, name: str) -> object | None:
        if name in self._deleted:
            return None
        value = self._base.get(name)
        if value is None:
            return None
        if isinstance(value, FunctionType):
            if value._symtab is not self._table:
                value = value.bound_to(self._table)
        elif isinstance(value, (Type, IdlSource)):
            return value
        else:
            value = _clone_binding(value, self._memo)
        self._own[name] = value
        self._lazy.add(name)
        return value

    def get(self, name: str, default: object | None = None) -> object | None:
        value = self._own.get(name)
        if value is None and name not in self._own:
            value = self._materialize(name)
            if value is None:
                return default
        return value

    def __contains__(self, name: object) -> bool:
        return name in self._own or (name in self._base and name not in self._deleted)

    def __getitem__(self, name: str) -> object:
        if name not in self:
            raise KeyError(name)
        return self.get(name)

    def __setitem__(self, name: str, value: object) -> None:
        self._own[name] = value
        self._lazy.discard(name)
        self._deleted.discard(name)

    def __delitem__(self, name: str) -> None:
        if name not in self:
            raise KeyError(name)
        self._own.pop(name, None)
        self._lazy.discard(name)
        if name in self._base:
            self._deleted.add(name)

    def keys(self) -> list[str]:
        own = self._own
        deleted = self._deleted
        keys = [name for name in self._base if name not in deleted]
        keys.extend(name for name in own if name not in self._base)
        return keys

    def __iter__(self):
        return iter(self.keys())

    def __len__(self) -> int:
        return len(self.keys())

    def values(self) -> list[object]:
        return [self.get(name) for name in self.keys()]

    def items(self) -> list[tuple[str, object]]:
        return [(name, self.get(name)) for name in self.keys()]

    def names_where(self, predicate: Callable[[object], bool]) -> list[str]:
        base_names = self._info.get(predicate)
        if base_names is None:
            base_names = tuple(name for name, value in self._base.items() if predicate(value))
            self._info[predicate] = base_names
        own = self._own
        deleted = self._deleted
        names = [name for name in base_names if name not in own and name not in deleted]
        names.extend(name for name, value in own.items() if predicate(value))
        return names

    def touched(self) -> list[str]:
        """Names whose binding this scope has copied, replaced or added."""
        return list(self._own)

    def state_key(self, describe: Callable[[object], Hashable]) -> Hashable:
        info = self._info
        token = info.get("token")
        if token is None:
            token = info["token"] = object()
        base_states = info.get(describe)
        if base_states is None:
            base_states = info[describe] = {}
        base = self._base
        diffs = []
        for name, value in self._own.items():
            state = describe(value)
            if name in base:
                base_state = base_states.get(name, _MISSING)
                if base_state is _MISSING:
                    base_state = base_states[name] = describe(base[name])
                if state == base_state:
                    continue
            diffs.append((name, state))
        diffs.extend((name, _MISSING) for name in self._deleted)
        diffs.sort(key=lambda item: item[0])
        return token, tuple(diffs)

    def freeze(self) -> None:
        """Make the current bindings the shared base of this table and its clones."""
        merged = {name: value for name, value in self._base.items() if name not in self._deleted}
        merged.update(self._own)
        self._base = merged
        self._info = {}
        self._own = {}
        self._lazy = set()
        self._deleted = set()
        self._memo = {}

    def clone(self, table: SymbolTable, memo: dict[int, object]) -> _GlobalScope:
        result = _GlobalScope(table, base=self._base)
        result._info = self._info
        result._deleted = set(self._deleted)
        for name, value in self._own.items():
            if name in self._lazy and (
                isinstance(value, FunctionType) or _unchanged(value, self._base.get(name))
            ):
                continue
            result._own[name] = (
                value.bound_to(table)
                if isinstance(value, FunctionType)
                else _clone_binding(value, memo)
            )
        return result


class SymbolTable:
    """A scoped symbol table holding known symbols at a point during IDL compilation.

    The architecture context comes from an :class:`IdlEnvironment`.
    """

    def __init__(self, environment: IdlEnvironment | None = None) -> None:
        env = environment if environment is not None else IdlEnvironment()
        self._env = env
        self._mxlen = env.mxlen
        self._name = env.name
        self._callstack: list[object | None] = [None]
        self._memo = _Memo()

        scope0: dict[str, object] = {
            "Boolean": BOOL_TYPE,
            "true": Var("true", BOOL_TYPE, True),
            "false": Var("false", BOOL_TYPE, False),
        }
        self._scopes: list[dict[str, object]] = [_GlobalScope(self, scope0)]  # type: ignore[list-item]

        for rf in env.register_files:
            if rf.name in env.register_file_max_widths:
                int_width = env.register_file_max_widths[rf.name]
            else:
                width = env.eval_register_length(rf.register_length, self._mxlen)
                if not isinstance(width, int):
                    raise IdlInternalError(
                        f"Cannot determine max register width for '{rf.name}'. "
                        "Pass register_file_max_widths= to IdlEnvironment."
                    )
                int_width = width
            elem_type = RegFileElementType(rf.name, int_width, max_width=int_width)
            array_type = Type(
                TypeKind.ARRAY,
                sub_type=elem_type,
                width=len(rf.registers),
                qualifiers=(Qualifier.GLOBAL,),
            )
            scope0[rf.name] = Var(rf.name, array_type)
            scope0[f"{rf.name}Reg"] = elem_type

        for builtin_var in env.builtin_global_vars:
            self.add_unique(builtin_var.name, _clone_binding(builtin_var, {}))
        for enum_def in env.builtin_enums:
            self.add_unique(
                enum_def.name,
                EnumerationType(
                    enum_def.name, enum_def.element_names, enum_def.element_values, builtin=True
                ),
            )

        self._builtin_funcs = env.builtin_funcs
        self._csrs = tuple(env.csrs)
        csr_hash: dict[str, CsrLike] = {}
        for csr in self._csrs:
            csr_hash[csr.name] = csr
        self._csr_hash = csr_hash

    # -- basic accessors -------------------------------------------------

    @property
    def mxlen(self) -> int | None:
        return self._mxlen

    @property
    def name(self) -> str:
        return self._name

    @property
    def builtin_funcs(self) -> BuiltinFunctionCallbacks | None:
        return self._builtin_funcs

    @property
    def possible_xlens(self) -> tuple[int, ...]:
        """Possible XLEN values, from the environment callback."""
        if self._memo.possible_xlens is None:
            if self._env.possible_xlens_cb is None:
                raise IdlInternalError(
                    "Symbol table was not initialized with a possible xlens callback, "
                    "so possible_xlens is not available"
                )
            self._memo.possible_xlens = tuple(self._env.possible_xlens_cb())
        return self._memo.possible_xlens

    @property
    def multi_xlen(self) -> bool:
        """Whether more than one XLEN is possible."""
        return len(self.possible_xlens) > 1

    # -- CSRs --------------------------------------------------------------

    def csr_exists(self, csr_name: str) -> bool:
        """Whether a CSR named ``csr_name`` exists."""
        return csr_name in self._csr_hash

    @property
    def csr_hash(self) -> dict[str, CsrLike]:
        """The live mapping of CSR names to CSRs."""
        return self._csr_hash

    def csr(self, csr_name: str) -> CsrLike | None:
        """The CSR named ``csr_name``, or ``None``."""
        return self._csr_hash.get(csr_name)

    # -- params --------------------------------------------------------------

    @property
    def params_hash(self) -> dict[str, RuntimeParamLike]:
        """Mapping of parameter names to parameters."""
        if self._memo.params_hash is None:
            self._memo.params_hash = {p.name: p for p in self._env.params}
        return self._memo.params_hash

    def param(self, param_name: str) -> RuntimeParamLike | None:
        """The parameter named ``param_name``, or ``None``."""
        return self.params_hash.get(param_name)

    # -- scope stack -------------------------------------------------------

    def push(self, ast: object | None = None) -> SymbolTable:
        """Push a new (empty) scope."""
        self._scopes.append({})
        self._callstack.append(ast)
        return self

    def pop(self) -> None:
        """Pop the innermost scope."""
        if len(self._scopes) == 1:
            raise IdlInternalError("popping the symbol table would remove global scope")
        self._scopes.pop()
        self._callstack.pop()

    @property
    def callstack(self) -> str:
        """The call stack as a diagnostic string.

        Renders each pushed scope's associated AST node as
        ``{input_file}:{lineno}`` (or ``""`` for ``None``, e.g. the
        always-present global-scope entry), most-recent first. Uses
        ``getattr`` rather than a ``Protocol`` since this is purely a
        diagnostic string and any future AST node need only expose these
        two attributes.
        """
        lines: list[str] = []
        for ast in reversed(self._callstack):
            if ast is None:
                lines.append("")
            else:
                input_file = getattr(ast, "input_file", None)
                lineno = getattr(ast, "lineno", None)
                lines.append(f"{input_file}:{lineno}")
        return "\n".join(lines)

    @property
    def levels(self) -> int:
        """Number of scopes, including the global scope."""
        return len(self._scopes)

    @property
    def at_global_scope(self) -> bool:
        """Whether only the global scope is present."""
        return len(self._scopes) == 1

    # -- lookup --------------------------------------------------------------

    def has_key(self, name: str) -> bool:
        """Whether ``name`` is defined at any scope."""
        return any(name in scope for scope in self._scopes)

    def __contains__(self, name: str) -> bool:
        return self.has_key(name)

    def keys_pretty(self) -> list[list[str]]:
        """Symbol names for each scope, outermost first."""
        return [list(scope.keys()) for scope in self._scopes]

    def get(self, name: str) -> object | None:
        """Look up ``name`` scope by scope, innermost first."""
        for scope in reversed(self._scopes):
            value = scope.get(name)
            if value is not None:
                return value
        return None

    def get_from(self, name: str, level: int) -> object | None:
        """Look up ``name`` in scopes below ``level``, innermost first."""
        if level <= 0:
            raise IdlInternalError("level must be positive")
        if level >= self.levels:
            raise IdlInternalError(f"There is no level {level}")
        for scope in reversed(self._scopes[0:level]):
            if name in scope:
                return scope[name]
        return None

    def get_global(self, name: str) -> object | None:
        """Look up ``name`` in the global scope."""
        return self.get_from(name, 1)

    def find_all(
        self, predicate: Callable[[object], bool], *, single_scope: bool = False
    ) -> list[object]:
        """Values that satisfy ``predicate``, innermost scope first.

        With ``single_scope``, stop after the first scope that has a match.
        """
        matches: list[object] = []
        for scope in reversed(self._scopes):
            for value in scope.values():
                if predicate(value):
                    matches.append(value)
            if single_scope and matches:
                break
        return matches

    # -- mutation --------------------------------------------------------------

    def add(self, name: str, value: object) -> None:
        """Add (or overwrite) a symbol at the innermost scope."""
        self._scopes[-1][name] = value

    def defined_in_current_scope(self, name: str) -> bool:
        """Whether a declaration would replace a binding in its own scope."""
        return name in self._scopes[-1]

    def add_unique(self, name: str, value: object) -> None:
        """Like :meth:`add`, but raises if ``name`` is already defined at any scope."""
        if any(name in scope for scope in self._scopes):
            raise DuplicateSymbolError(f"Symbol {name} already defined as {self.get(name)}")
        self._scopes[-1][name] = value

    def delete(self, name: str) -> None:
        """Delete a symbol from the innermost scope."""
        if name not in self._scopes[-1]:
            raise IdlInternalError(f"No symbol {name} at outer scope")
        del self._scopes[-1][name]

    def add_above_unique(self, name: str, value: object) -> None:
        """Add to the scope above the innermost one, unique across all scopes but the innermost."""
        if len(self._scopes) <= 1:
            raise IdlInternalError("There is only one scope")
        if any(name in scope for scope in self._scopes[:-1]):
            raise IdlInternalError(f"Symbol {name} already defined")
        self._scopes[-2][name] = value

    def add_at_unique(self, level: int, name: str, value: object) -> None:
        """Add at a specific scope level, unique across scopes below it."""
        if level >= len(self._scopes):
            raise IdlInternalError(f"Level {level} is too large {len(self._scopes)}")
        if any(name in scope for scope in self._scopes[:level]):
            raise IdlInternalError(f"Symbol {name} already defined")
        self._scopes[level][name] = value

    # -- snapshotting --------------------------------------------------------------

    def snapshot_values(self) -> list[tuple[Var, object]]:
        """Capture the current value of every ``Var`` in non-global scopes.

        Returns a list of pairs, not a dict keyed by ``Var``, so equal vars
        cannot collide.
        """
        snapshot: list[tuple[Var, object]] = []
        for scope in self._scopes[1:]:
            for value in scope.values():
                if isinstance(value, Var):
                    snapshot.append((value, value.value))
        return snapshot

    def restore_values(self, snapshot: Iterable[tuple[Var, object]]) -> None:
        """Restore ``Var`` values from a snapshot produced by :meth:`snapshot_values`."""
        for var, value in snapshot:
            var.value = value

    # -- cloning --------------------------------------------------------------

    def global_clone(self) -> SymbolTable:
        """Return an independent table containing only copied global bindings."""
        return self._clone_scopes(self._scopes[:1], self._callstack[:1])

    def _clone_scopes(
        self, scopes: Sequence[dict[str, object]], callstack: Sequence[object | None]
    ) -> SymbolTable:
        clone = object.__new__(SymbolTable)
        clone._callstack = list(callstack)
        clone._mxlen = self._mxlen
        clone._name = self._name
        clone._memo = self._memo.copy()
        clone._env = self._env
        clone._builtin_funcs = self._builtin_funcs
        clone._csrs = self._csrs
        clone._csr_hash = dict(self._csr_hash)
        memo: dict[int, object] = {}
        clone._scopes = [scopes[0].clone(clone, memo)]  # type: ignore[attr-defined]
        clone._scopes.extend(
            {key: _clone_binding(value, memo) for key, value in scope.items()}
            for scope in scopes[1:]
        )
        return clone

    def global_names_where(self, predicate: Callable[[object], bool]) -> list[str]:
        """Names of current global bindings satisfying a pure, binding-local predicate.

        ``predicate`` must depend only on the binding's identity-stable
        properties, so results for shared unmodified bindings can be reused.
        """
        return self._scopes[0].names_where(predicate)  # type: ignore[attr-defined]

    def touched_global_names(self) -> list[str]:
        """Global names this table has read, replaced or added since cloning.

        Any other global binding is still identical to the shared frozen base
        and to every other table cloned from the same source.
        """
        return self._scopes[0].touched()  # type: ignore[attr-defined]

    def global_state_key(self, describe: Callable[[object], Hashable]) -> Hashable:
        """A key that is equal for two tables only when their global states are equal.

        Tables cloned from the same frozen source with equal states get equal
        keys. ``describe`` maps a binding to a hashable state and must be a pure,
        long-lived function (results for the shared base are cached on it).
        """
        return self._scopes[0].state_key(describe)  # type: ignore[attr-defined]

    def freeze_globals(self) -> None:
        """Share the current global bindings with later clones without copying them.

        The table and each clone still receive independent copies of mutable
        bindings when they first access them, so callers must not retain
        global ``Var`` objects obtained before freezing.
        """
        self._scopes[0].freeze()  # type: ignore[attr-defined]

    def release(self) -> None:
        """Do nothing. Clones need no release."""

    def deep_clone(self, *, clone_values: bool = True) -> SymbolTable:
        """Return independent scopes, bindings and nested values.

        ``clone_values`` has no effect. Mutable values are always isolated,
        also when the caller passes ``False``.
        """
        return self._clone_scopes(self._scopes, self._callstack)

    def __repr__(self) -> str:
        return f"SymbolTable[{self._name}]"
