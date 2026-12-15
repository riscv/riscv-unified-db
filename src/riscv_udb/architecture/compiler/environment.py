# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Adapter: build an ``riscv_udb.idl`` :class:`~riscv_udb.idl.symbols.IdlEnvironment` from a
:class:`~riscv_udb.architecture.configured.ConfiguredArchitecture`.

``riscv_udb.idl`` does not import ``riscv_udb.architecture.configured``. The architecture reaches the
IDL compiler through an explicit value (:class:`~riscv_udb.idl.symbols.IdlEnvironment`).
This module builds that value, so it lives outside ``riscv_udb.idl``.

Notes
-----

1. **Globals and includes.** Runtime and register-width bootstrap tables
   load captured ``isa/globals.isa`` and included sources through
   :mod:`riscv_udb.architecture.compiler.globals`, then delegate registration to the ordinary
   compiler. Missing/cyclic sources and compiler errors are explicit. No repository
   paths are reopened and no bundled files replace custom sources. An optional
   post-registration hook remains available for additional caller bindings.

2. **Register-file max widths.** :func:`_register_file_max_widths` builds a
   bootstrap ``SymbolTable`` with the callbacks from
   :func:`_bootstrap_builtin_funcs`. It parses each register file's
   ``register_length()`` body, type-checks it, and evaluates its maximum with
   :mod:`riscv_udb.idl.value_bounds`.
   Generated predicates use ordinary registered function symbols and native
   function-call semantics.
   Unsupported expressions and unknown maxima raise rather than guessing;
   callers may also pass an explicit ``register_file_max_widths`` override to
   :func:`idl_environment`.

3. **CSR descriptors** live in :mod:`riscv_udb.architecture.compiler.csrs`. Parent and own
   conditions govern field existence; structural base restrictions use an
   unpinned solver with database invariants, never the configured machine width.
   Dynamic ``type()`` and
   ``reset_value()`` bodies use :mod:`riscv_udb.architecture.compiler.compile` and ordinary evaluation;
   unresolved values and missing source/type prerequisites remain explicit.

4. **Symbolic IDL requirements.** Architecture construction compiles parameter,
   extension-version and configuration requirements before solver encoding.
   Extension callbacks therefore see cross-parameter invariants such as
   ``MXLEN == 32 -> !$array_includes?(SXLEN, 64);`` and prove the corresponding
   64-bit supervisor extensions absent under ``rv32``. The translation-only
   bootstrap stays independent of runtime CSR evaluation and does not query a
   partly initialized architecture.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from riscv_udb.architecture.compiler import csrs as _csr_environment
from riscv_udb.architecture.compiler.csrs import _CsrAdapter, _StructuralBases
from riscv_udb.architecture.configuration import ConfigurationKind, Presence
from riscv_udb.conditions.expressions import AnyOf, ExtensionTerm, parse_condition
from riscv_udb.idl import value_bounds
from riscv_udb.idl.ast import ReturnStatement
from riscv_udb.idl.errors import IdlInternalError
from riscv_udb.idl.parser import parse_function_body
from riscv_udb.idl.symbols import (
    BuiltinFunctionCallbacks,
    EnumDef,
    IdlEnvironment,
    SymbolTable,
    Var,
)
from riscv_udb.idl.types import Type, TypeKind
from riscv_udb.versions import VersionRequirement

if TYPE_CHECKING:
    from riscv_udb.architecture.configuration import ExtensionSelection
    from riscv_udb.architecture.configured import ConfiguredArchitecture
    from riscv_udb.database.database import Database, Record

__all__ = [
    "condition_symbol_table",
    "idl_environment",
    "symbol_table",
]

_CsrFieldAdapter = _csr_environment._CsrFieldAdapter

_MODES = ("S", "U", "VS", "VU")
_MODE_EXTENSION = {"S": "S", "U": "U", "VS": "H", "VU": "H"}
_MODE_PARAM = {"S": "SXLEN", "U": "UXLEN", "VS": "VSXLEN", "VU": "VUXLEN"}


# ---------------------------------------------------------------------------
# Schema / parameter adapters (SchemaLike / RuntimeParamLike)
# ---------------------------------------------------------------------------


class _SchemaAdapter:
    """Parameter schema adapter. Implements ``SchemaLike``."""

    __slots__ = ("_schema",)

    def __init__(self, schema: Mapping[str, Any]) -> None:
        self._schema = schema

    @property
    def to_idl_type(self) -> Type:
        idl_type = Type.from_json_schema(self._schema)
        if idl_type is None:
            raise IdlInternalError(f"Cannot convert schema {self._schema!r} to an IDL type")
        return idl_type

    @property
    def max_val_known(self) -> bool:
        return self.to_idl_type.kind is TypeKind.BITS and (
            "const" in self._schema or "maximum" in self._schema or "enum" in self._schema
        )

    @property
    def max_val(self) -> int:
        if "const" in self._schema:
            return self._schema["const"]
        if "enum" in self._schema:
            return max(self._schema["enum"])
        if "maximum" in self._schema:
            return self._schema["maximum"]
        raise IdlInternalError("Schema max_val is not known")

    @property
    def min_val_known(self) -> bool:
        return self.to_idl_type.kind is TypeKind.BITS and (
            "const" in self._schema or "minimum" in self._schema or "enum" in self._schema
        )

    @property
    def min_val(self) -> int:
        if "const" in self._schema:
            return self._schema["const"]
        if "enum" in self._schema:
            return min(self._schema["enum"])
        if "minimum" in self._schema:
            return self._schema["minimum"]
        raise IdlInternalError("Schema min_val is not known")


_UNSET = object()


class _ParameterAdapter:
    """Parameter adapter, with or without a value. Implements ``RuntimeParamLike``."""

    __slots__ = ("_record", "_value")

    def __init__(self, record: Record, value: object = _UNSET) -> None:
        self._record = record
        self._value = value

    @property
    def name(self) -> str:
        return self._record.name

    @property
    def description(self) -> str:
        return self._record.data.get("description", "")

    @property
    def schema(self) -> _SchemaAdapter:
        return _SchemaAdapter(self._record.data["schema"])

    @property
    def value_known(self) -> bool:
        return self._value is not _UNSET

    @property
    def value(self) -> object:
        return None if self._value is _UNSET else self._value

    @property
    def idl_type(self) -> Type:
        return self.schema.to_idl_type.make_const()


def _all_params(cfg_arch: ConfiguredArchitecture) -> list[_ParameterAdapter]:
    """Every database parameter, with or without a config value.

    Unlike ``ConfiguredArchitecture.parameters_without_values``/``out_of_scope_parameters``
    (which filter by solver-derived presence), this does not filter. Parameters with a
    config value come first.
    """
    config_params = cfg_arch.configuration.params
    records = cfg_arch.database.objects("parameter")
    by_name = {record.name: record for record in records}

    result: list[_ParameterAdapter] = []
    for name, value in config_params.items():
        record = by_name.get(name)
        if record is not None:
            result.append(_ParameterAdapter(record, value))
    result.extend(
        _ParameterAdapter(record) for record in records if record.name not in config_params
    )
    return result


def _param_var(param: _ParameterAdapter) -> Var:
    idl_type = param.idl_type
    if param.value_known:
        return Var(param.name, idl_type, param.value, param=True)
    return Var(param.name, idl_type, param=True)


# ---------------------------------------------------------------------------
# Builtin enums
# ---------------------------------------------------------------------------


def _builtin_enums(database: Database) -> tuple[EnumDef, ...]:
    """Builtin enums ``ExtensionName``, ``ExceptionCode``, and ``InterruptCode``.

    All three are built from the *entire* unfiltered database (not just what's
    possible/mandatory under this configuration).
    """
    extensions = database.extensions
    extension_name = EnumDef(
        name="ExtensionName",
        element_values=tuple(range(1, len(extensions) + 1)),
        element_names=tuple(extension.name for extension in extensions),
    )

    exception_codes = database.objects("exception_code")
    exception_code = EnumDef(
        name="ExceptionCode",
        element_values=tuple(record.data["num"] for record in exception_codes),
        element_names=tuple(record.name for record in exception_codes),
    )

    interrupt_codes = database.objects("interrupt_code")
    interrupt_code = EnumDef(
        name="InterruptCode",
        element_values=tuple(record.data["num"] for record in interrupt_codes),
        element_names=tuple(record.name for record in interrupt_codes),
    )
    return (extension_name, exception_code, interrupt_code)


# ---------------------------------------------------------------------------
# implemented? / implemented_version? / implemented_csr? callbacks
# ---------------------------------------------------------------------------


def _selection_matches(
    cfg_arch: ConfiguredArchitecture,
    selection: ExtensionSelection,
    name: str,
    version: str | None,
) -> bool:
    """Whether config *selection* covers extension *name* at *version* (or any version).

    *version*, when given, is a **version requirement string** (e.g.
    ``"<= 1.9.1"``, matching how real IDL calls ``implemented_version?()`` --
    see e.g. ``spec/std/isa/isa/interrupts.idl``) -- not a bare version.

    This is a literal (non-solver) check. When *version* is given, *every*
    extension version that satisfies the selection's own requirements must
    also satisfy the query. For a full config, the selection pins one
    version, so this checks that version.
    """
    if selection.name != name:
        return False
    if version is None:
        return True
    extension = cfg_arch.database.extension(name)
    query = VersionRequirement.parse(version)
    satisfying = [
        v
        for v in extension.versions
        if all(req.matches(v.version) for req in selection.requirements)
    ]
    return bool(satisfying) and all(query.matches(v.version) for v in satisfying)


def _ext_literal(cfg_arch: ConfiguredArchitecture, name: str, version: str | None = None) -> bool:
    """Whether the config selects extension *name* (at *version*): a literal (non-solver) closed-world lookup."""
    config = cfg_arch.configuration
    if config.kind is ConfigurationKind.FULL:
        return any(_selection_matches(cfg_arch, sel, name, version) for sel in config.extensions)
    if config.kind is ConfigurationKind.PARTIAL:
        return any(
            _selection_matches(cfg_arch, sel, name, version)
            for sel in config.extensions
            if sel.presence is Presence.MANDATORY
        )
    return False


def _ext_prohibited(cfg_arch: ConfiguredArchitecture, name: str) -> bool:
    """An extension is prohibited only when its entire requested condition is absent."""
    from riscv_udb.architecture.configured import QueryPresence

    if not any(extension.name == name for extension in cfg_arch.database.extensions):
        return True
    return cfg_arch.condition_presence(ExtensionTerm(name)) is QueryPresence.ABSENT


def _implemented(cfg_arch: ConfiguredArchitecture) -> Callable[[str], bool | None]:
    def callback(name: str) -> bool | None:
        return _presence_value(cfg_arch.condition_presence(ExtensionTerm(name)))

    return callback


def _implemented_version(cfg_arch: ConfiguredArchitecture) -> Callable[[str, str], bool | None]:
    """``version`` is a version *requirement* string (e.g. ``"<= 1.9.1"``), matching how
    real IDL calls ``implemented_version?()`` -- not a bare version.
    """

    def callback(name: str, version: str) -> bool | None:
        condition = ExtensionTerm(name, (VersionRequirement.parse(version),))
        return _presence_value(cfg_arch.condition_presence(condition))

    return callback


def _presence_value(presence: Any) -> bool | None:
    from riscv_udb.architecture.configured import QueryPresence

    if presence is QueryPresence.MANDATORY:
        return True
    if presence is QueryPresence.ABSENT:
        return False
    return None


def _implemented_csr_callback(cfg_arch: ConfiguredArchitecture) -> Callable[[int], bool | None]:
    """The ``implemented_csr?`` callback.

    Returns ``False`` for an address with no CSR. Otherwise it uses the
    solver-backed presence of the CSRs' ``definedBy`` conditions for all
    config kinds, so it returns ``True`` or ``False`` when presence is
    decidable and ``None`` when it is not.
    """
    csrs_by_address: dict[int, list[Record]] = {}
    for record in cfg_arch.database.objects("csr"):
        address = record.data.get("address")
        if isinstance(address, int):
            csrs_by_address.setdefault(address, []).append(record)

    def callback(csr_addr: int) -> bool | None:
        records = csrs_by_address.get(csr_addr, ())
        if not records:
            return False
        condition = AnyOf(
            tuple(parse_condition(record.data.get("definedBy", True)) for record in records)
        )
        return _presence_value(cfg_arch.condition_presence(condition))

    return callback


def _builtin_funcs(cfg_arch: ConfiguredArchitecture) -> BuiltinFunctionCallbacks:
    return BuiltinFunctionCallbacks(
        implemented=_implemented(cfg_arch),
        implemented_version=_implemented_version(cfg_arch),
        implemented_csr=_implemented_csr_callback(cfg_arch),
    )


# ---------------------------------------------------------------------------
# mxlen / possible_xlens
# ---------------------------------------------------------------------------


def _param_size(cfg_arch: ConfiguredArchitecture, name: str) -> int:
    value = cfg_arch.configuration.params.get(name)
    if value is None:
        return 0
    if isinstance(value, (list, tuple)):
        return len(value)
    return 1


def multi_xlen_in_mode(cfg_arch: ConfiguredArchitecture, mode: str) -> bool:
    """Whether *mode* can have more than one XLEN under the config."""
    config = cfg_arch.configuration
    mxlen = config.mxlen
    if mxlen == 32:
        return False
    if mode in ("M", "D"):
        return mxlen is None

    extension = _MODE_EXTENSION[mode]
    param = _MODE_PARAM[mode]

    if mode == "S":
        if config.kind is ConfigurationKind.UNCONFIGURED:
            return True
        if config.kind is ConfigurationKind.FULL:
            return _ext_literal(cfg_arch, extension) and _param_size(cfg_arch, param) > 1
        if _ext_prohibited(cfg_arch, extension):
            return False
        if not _ext_literal(cfg_arch, extension):
            return True
        if param not in config.params:
            return True
        return _param_size(cfg_arch, param) > 1

    # U, VS, VU: the prohibited-extension check happens *before* the
    # unconfigured check. The order is different from the "S" branch above.
    if _ext_prohibited(cfg_arch, extension):
        return False
    if config.kind is ConfigurationKind.UNCONFIGURED:
        return True
    if config.kind is ConfigurationKind.FULL:
        return _ext_literal(cfg_arch, extension) and _param_size(cfg_arch, param) > 1
    if not _ext_literal(cfg_arch, extension):
        return True
    if param not in config.params:
        return True
    return _param_size(cfg_arch, param) > 1


def multi_xlen(cfg_arch: ConfiguredArchitecture) -> bool:
    """Whether any mode can have more than one XLEN under the config."""
    if cfg_arch.configuration.mxlen is None:
        return True
    return any(multi_xlen_in_mode(cfg_arch, mode) for mode in _MODES)


def possible_xlens(cfg_arch: ConfiguredArchitecture) -> tuple[int, ...]:
    """Possible XLEN values under the config."""
    if multi_xlen(cfg_arch):
        return (32, 64)
    mxlen = cfg_arch.configuration.mxlen
    assert mxlen is not None  # multi_xlen() is True whenever mxlen is None
    return (mxlen,)


# ---------------------------------------------------------------------------
# Register files
# ---------------------------------------------------------------------------


class _RegisterFileAdapter:
    """Register file adapter. Implements ``RegisterFileLike``."""

    __slots__ = ("_record",)

    def __init__(self, record: Record) -> None:
        self._record = record

    @property
    def name(self) -> str:
        return self._record.name

    @property
    def register_length(self) -> str:
        return self._record.data["register_length()"]

    @property
    def registers(self) -> Sequence[object]:
        return self._record.data.get("registers", [])


def _bootstrap_builtin_funcs(cfg_arch: ConfiguredArchitecture) -> BuiltinFunctionCallbacks:
    """``implemented?``/``implemented_version?`` for the bootstrap symtab that
    computes ``register_file_max_widths``. This tri-state is **different** from
    :func:`_builtin_funcs`.

    For a fully configured arch, the callbacks return the literal lookup (no ``None``).
    For other configs, they return ``True`` when the literal lookup is true, and
    ``None`` (unknown) otherwise. Thus a fully configured arch's register file can have
    a *smaller* max width than a partially configured one's: only the latter explores
    both ternary branches.

    ``implemented_csr?`` uses :func:`_implemented_csr_callback` unchanged.
    """

    def implemented(name: str) -> bool | None:
        if cfg_arch.configuration.kind is ConfigurationKind.FULL:
            return _ext_literal(cfg_arch, name)
        return True if _ext_literal(cfg_arch, name) else None

    def implemented_version(name: str, version: str) -> bool | None:
        if cfg_arch.configuration.kind is ConfigurationKind.FULL:
            return _ext_literal(cfg_arch, name, version)
        return True if _ext_literal(cfg_arch, name, version) else None

    return BuiltinFunctionCallbacks(
        implemented=implemented,
        implemented_version=implemented_version,
        implemented_csr=_implemented_csr_callback(cfg_arch),
    )


def _register_length_expression(rf: _RegisterFileAdapter) -> Any:
    """Parse ``rf``'s ``register_length()`` IDL function body (real parser) and return
    its single ``return`` expression.
    """
    body = parse_function_body(rf.register_length)
    if len(body.stmts) != 1 or not isinstance(body.stmts[0], ReturnStatement):
        raise IdlInternalError(
            f"register_length() body for {rf.name!r} is not a single return statement: "
            f"{rf.register_length!r}"
        )
    (expr,) = body.stmts[0].return_expression.return_value_nodes
    return expr


def _register_file_max_width(rf: _RegisterFileAdapter, bootstrap_symtab: SymbolTable) -> int:
    """Compute the max width of one register file:
    parse the ``register_length()`` body, type-check it, and take
    :func:`value_bounds.max_value` against a *bootstrap* symbol table (see
    :func:`_bootstrap_builtin_funcs`).

    Function signatures must be registered normally; unsupported compiler paths
    and unknown widths are not suppressed.
    """
    expr = _register_length_expression(rf)
    expr.type_check(bootstrap_symtab)
    max_width = value_bounds.max_value(expr, bootstrap_symtab)
    if max_width == value_bounds.UNKNOWN:
        raise IdlInternalError(
            f"Cannot determine max width for register file {rf.name!r} "
            f"(register_length() body: {rf.register_length!r})"
        )
    if not isinstance(max_width, int):
        raise IdlInternalError(f"Unexpected max_value result for {rf.name!r}: {max_width!r}")
    return max_width


def _register_file_max_widths(
    cfg_arch: ConfiguredArchitecture,
    register_files: Sequence[_RegisterFileAdapter],
    params: Sequence[_ParameterAdapter],
    mxlen: int | None,
    overrides: Mapping[str, int] | None,
) -> dict[str, int]:
    """Compute max widths for all register files. Builds
    a throwaway bootstrap ``SymbolTable`` (params, mxlen, enums, and the bootstrap-tri-state
    builtin callbacks from :func:`_bootstrap_builtin_funcs` -- *not* the real environment's),
    then compiles and evaluates each register file's ``register_length()`` against it.
    """
    if all(rf.name in (overrides or {}) for rf in register_files):
        return dict(overrides or {})

    bootstrap_env = IdlEnvironment(
        mxlen=mxlen,
        possible_xlens_cb=lambda: possible_xlens(cfg_arch),
        builtin_global_vars=tuple(_param_var(param) for param in params),
        builtin_enums=_builtin_enums(cfg_arch.database),
        builtin_funcs=_bootstrap_builtin_funcs(cfg_arch),
        csrs=(),
        params=tuple(params),
        name=f"{cfg_arch.name}/bootstrap",
        register_files=(),
        register_file_max_widths={},
    )
    bootstrap_symtab = SymbolTable(bootstrap_env)
    from riscv_udb.architecture.compiler.condition_environment import add_predicate_signatures
    from riscv_udb.architecture.compiler.globals import global_ast

    globals_ast = global_ast(cfg_arch.database)
    if globals_ast is None:
        add_predicate_signatures(bootstrap_symtab)
    else:
        globals_ast.add_global_symbols(bootstrap_symtab)

    widths: dict[str, int] = dict(overrides or {})
    for rf in register_files:
        if rf.name in widths:
            continue
        widths[rf.name] = _register_file_max_width(rf, bootstrap_symtab)
    return widths


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def idl_environment(
    cfg_arch: ConfiguredArchitecture,
    *,
    register_file_max_widths: Mapping[str, int] | None = None,
) -> IdlEnvironment:
    """Build an :class:`~riscv_udb.idl.symbols.IdlEnvironment` for *cfg_arch*.

    Args:
        cfg_arch: The configured architecture to build an environment for.
        register_file_max_widths: Optional override/pre-seed for register files
            whose IDL body requires unavailable compiler semantics. Takes priority
            over the parsed expression's max_value result.
    """
    params = _all_params(cfg_arch)
    builtin_global_vars = tuple(_param_var(param) for param in params)

    register_files = tuple(
        _RegisterFileAdapter(record) for record in cfg_arch.database.objects("register_file")
    )
    mxlen = cfg_arch.configuration.mxlen
    max_widths = _register_file_max_widths(
        cfg_arch, register_files, params, mxlen, register_file_max_widths
    )

    bases = _StructuralBases(cfg_arch)
    csrs = tuple(
        _CsrAdapter(cfg_arch, record, bases) for record in cfg_arch.database.objects("csr")
    )

    return IdlEnvironment(
        mxlen=mxlen,
        possible_xlens_cb=lambda: possible_xlens(cfg_arch),
        builtin_global_vars=builtin_global_vars,
        builtin_enums=_builtin_enums(cfg_arch.database),
        builtin_funcs=_builtin_funcs(cfg_arch),
        csrs=csrs,
        params=tuple(params),
        name=cfg_arch.name,
        register_files=register_files,
        register_file_max_widths=max_widths,
    )


def condition_symbol_table(resolved_database: Database) -> SymbolTable:
    """Build an isolated symbolic table for condition translation.

    No configuration, solver, register files, CSR evaluation or specialized globals
    are accessed. Generated predicate signatures use normal ``FunctionType`` symbols;
    parsing/type-checking/calls remain the responsibility of the IDL compiler.
    """
    from riscv_udb.architecture.compiler.condition_environment import (
        add_encoding_size_constant,
        add_predicate_signatures,
    )
    from riscv_udb.database.database import Database

    if not isinstance(resolved_database, Database):
        raise TypeError("condition_symbol_table requires a resolved database")
    params = tuple(_ParameterAdapter(record) for record in resolved_database.objects("parameter"))
    callbacks = BuiltinFunctionCallbacks(
        implemented=lambda name: None,
        implemented_version=lambda name, version: None,
        implemented_csr=lambda address: None,
    )
    env = IdlEnvironment(
        builtin_global_vars=tuple(_param_var(param) for param in params),
        builtin_enums=_builtin_enums(resolved_database),
        builtin_funcs=callbacks,
        params=params,
        name="conditions",
    )
    symtab = SymbolTable(env)
    add_predicate_signatures(symtab)
    add_encoding_size_constant(resolved_database, symtab)
    return symtab


def symbol_table(
    cfg_arch: ConfiguredArchitecture,
    *,
    register_file_max_widths: Mapping[str, int] | None = None,
    add_global_symbols: Callable[[SymbolTable], None] | None = None,
) -> SymbolTable:
    """Build a :class:`~riscv_udb.idl.symbols.SymbolTable` for *cfg_arch*.

    Args:
        cfg_arch: The configured architecture to build a symbol table for.
        register_file_max_widths: See :func:`idl_environment`.
        add_global_symbols: Optional additional post-construction hook, after
            genuine captured globals and includes have been registered.
    """
    from riscv_udb.architecture.compiler.condition_environment import add_predicate_signatures
    from riscv_udb.architecture.compiler.globals import global_ast

    env = idl_environment(cfg_arch, register_file_max_widths=register_file_max_widths)
    symtab = SymbolTable(env)
    globals_ast = global_ast(cfg_arch.database)
    if globals_ast is None:
        add_predicate_signatures(symtab)
    else:
        globals_ast.add_global_symbols(symtab)
    if add_global_symbols is not None:
        add_global_symbols(symtab)
    return symtab
