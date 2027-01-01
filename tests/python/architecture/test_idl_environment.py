# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Tests for ``riscv_udb.architecture.compiler.environment`` (the architecture-environment adapter)
and ``riscv_udb.idl.yaml_source`` (YAML->IDL source mapping).

Tests exercise the adapters' pure logic directly: schema/parameter conversion,
the structural register-width evaluator, extension-selection matching, real
configuration construction, and YAML source mapping against ``spec/`` files.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

import pytest

from riscv_udb import Configuration, Database
from riscv_udb.architecture.compiler.compile import ArchitectureCompiler
from riscv_udb.architecture.compiler.condition_environment import add_predicate_signatures
from riscv_udb.architecture.compiler.environment import (
    _CsrFieldAdapter,
    _param_var,
    _ParameterAdapter,
    _register_file_max_width,
    _RegisterFileAdapter,
    _SchemaAdapter,
    _selection_matches,
    condition_symbol_table,
    idl_environment,
    symbol_table,
)
from riscv_udb.idl import value_bounds
from riscv_udb.idl.ast import FunctionCallExpression
from riscv_udb.idl.errors import IdlInternalError, IdlSyntaxError, IdlTypeError, IdlValueUnknown
from riscv_udb.idl.parser import parse_expression, parse_function_body
from riscv_udb.idl.source import IdlSource
from riscv_udb.idl.symbols import (
    BuiltinFunctionCallbacks,
    EnumDef,
    IdlEnvironment,
    SymbolTable,
    Var,
)
from riscv_udb.idl.types import BOOL_TYPE, FunctionType, TypeKind
from riscv_udb.idl.yaml_source import (
    UnsupportedYamlIdlStyle,
    idl_field_source,
)
from riscv_udb.source import SourceText, parse_yaml

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]

# ---------------------------------------------------------------------------
# _SchemaAdapter / _ParameterAdapter
# ---------------------------------------------------------------------------


def test_schema_adapter_const_max_and_min_val() -> None:
    schema = _SchemaAdapter({"type": "integer", "const": 4})
    assert schema.max_val_known
    assert schema.max_val == 4
    assert schema.min_val_known
    assert schema.min_val == 4


def test_schema_adapter_enum_max_and_min_val() -> None:
    schema = _SchemaAdapter({"type": "integer", "enum": [1, 5, 3]})
    assert schema.max_val == 5
    assert schema.min_val == 1


def test_schema_adapter_maximum_minimum() -> None:
    schema = _SchemaAdapter({"type": "integer", "maximum": 200, "minimum": 10})
    assert schema.max_val == 200
    assert schema.min_val == 10


def test_schema_adapter_max_val_unknown_without_bound() -> None:
    schema = _SchemaAdapter({"type": "integer"})
    assert not schema.max_val_known
    assert not schema.min_val_known
    with pytest.raises(IdlInternalError):
        _ = schema.max_val


def test_schema_adapter_boolean_has_no_max_val() -> None:
    schema = _SchemaAdapter({"type": "boolean"})
    assert not schema.max_val_known
    assert not schema.min_val_known


def test_schema_adapter_array_to_idl_type() -> None:
    schema = _SchemaAdapter(
        {"type": "array", "items": {"type": "integer", "maximum": 7}, "minItems": 2, "maxItems": 2}
    )
    idl_type = schema.to_idl_type
    assert str(idl_type) == "array of Bits<3>"


class _FakeRecord:
    """Minimal ``Record``-shaped stand-in for ``_ParameterAdapter`` tests."""

    def __init__(self, name: str, schema: dict) -> None:
        self.name = name
        self.data = {"schema": schema, "description": f"{name} description"}


def test_parameter_adapter_idl_type_is_const() -> None:
    param = _ParameterAdapter(_FakeRecord("MXLEN", {"type": "integer", "maximum": 64}))
    assert param.idl_type.is_const
    assert not param.value_known
    assert param.value is None


def test_parameter_adapter_with_value() -> None:
    param = _ParameterAdapter(_FakeRecord("MXLEN", {"type": "integer", "maximum": 64}), value=32)
    assert param.value_known
    assert param.value == 32


# ---------------------------------------------------------------------------
# riscv_udb.idl.value_bounds
# (TestTernaryMaxMinValue)
# ---------------------------------------------------------------------------


def _bootstrap_symtab(
    *,
    mxlen: int | None = 64,
    global_vars: tuple[Var, ...] = (),
    params: tuple[_ParameterAdapter, ...] = (),
    implemented=lambda name: None,
    implemented_version=lambda name, version: None,
    implemented_csr=lambda addr: None,
) -> SymbolTable:
    env = IdlEnvironment(
        mxlen=mxlen,
        possible_xlens_cb=lambda: (mxlen,) if mxlen is not None else (32, 64),
        builtin_global_vars=global_vars,
        builtin_enums=(EnumDef("ExtensionName", (0, 1), ("Q", "D")),),
        builtin_funcs=BuiltinFunctionCallbacks(
            implemented=implemented,
            implemented_version=implemented_version,
            implemented_csr=implemented_csr,
        ),
        params=params,
        name="test/bootstrap",
    )
    symtab = SymbolTable(env)
    add_predicate_signatures(symtab)
    return symtab


def test_value_bounds_ternary_unknown_condition_explores_both_branches() -> None:
    # `flag ? 64 : 32` where `flag` is an unvalued Boolean Var -> max=64, min=32.
    flag = Var("flag", BOOL_TYPE)
    symtab = _bootstrap_symtab(global_vars=(flag,))
    expr = parse_expression("flag ? 64 : 32")
    assert value_bounds.max_value(expr, symtab) == 64
    assert value_bounds.min_value(expr, symtab) == 32


def test_value_bounds_ternary_known_true_condition_follows_true_branch() -> None:
    symtab = _bootstrap_symtab()
    expr = parse_expression("true ? 32 : 64")
    assert value_bounds.max_value(expr, symtab) == 32
    assert value_bounds.min_value(expr, symtab) == 32


def test_value_bounds_ternary_known_false_condition_follows_false_branch() -> None:
    symtab = _bootstrap_symtab()
    expr = parse_expression("false ? 32 : 64")
    assert value_bounds.max_value(expr, symtab) == 64
    assert value_bounds.min_value(expr, symtab) == 64


def test_value_bounds_paren_expression_delegates_to_inner() -> None:
    symtab = _bootstrap_symtab()
    expr = parse_expression("(41)")
    assert value_bounds.max_value(expr, symtab) == 41
    assert value_bounds.min_value(expr, symtab) == 41


def test_value_bounds_id_known_value() -> None:
    param = _ParameterAdapter(_FakeRecord("MXLEN", {"type": "integer", "maximum": 64}), value=32)
    symtab = _bootstrap_symtab(global_vars=(_param_var(param),), params=(param,))
    expr = parse_expression("MXLEN")
    assert value_bounds.max_value(expr, symtab) == 32
    assert value_bounds.min_value(expr, symtab) == 32


def test_value_bounds_id_falls_back_to_param_schema() -> None:
    # No value known -> IdAst#max_value/#min_value fall back to schema.max_val/min_val.
    param = _ParameterAdapter(_FakeRecord("VLEN", {"type": "integer", "enum": [128, 65536]}))
    symtab = _bootstrap_symtab(global_vars=(_param_var(param),), params=(param,))
    expr = parse_expression("VLEN")
    assert value_bounds.max_value(expr, symtab) == 65536
    assert value_bounds.min_value(expr, symtab) == 128


def test_value_bounds_binary_expression_arithmetic_truncates() -> None:
    # Non-widening `+` truncates to the narrower literal-inferred width (IDL semantics,
    # not a bug): `2` and `3` each need 2 bits, so `2 + 3 == 5` truncates to 1.
    symtab = _bootstrap_symtab()
    expr = parse_expression("2 + 3")
    with pytest.warns(UserWarning, match="truncated"):
        assert value_bounds.max_value(expr, symtab) == 1
    with pytest.warns(UserWarning, match="truncated"):
        assert value_bounds.min_value(expr, symtab) == 1


def test_value_bounds_binary_expression_widening_operator() -> None:
    symtab = _bootstrap_symtab()
    expr = parse_expression("2 `+ 3")
    assert value_bounds.max_value(expr, symtab) == 5
    assert value_bounds.min_value(expr, symtab) == 5


def test_value_bounds_registered_builtin_predicate() -> None:
    symtab = _bootstrap_symtab(implemented=lambda name: name == "Q")
    expr = parse_expression("implemented?(ExtensionName::Q) ? 128 : 32")
    expr.type_check(symtab)
    assert value_bounds.max_value(expr, symtab) == 128
    symtab_false = _bootstrap_symtab(implemented=lambda name: False)
    assert value_bounds.max_value(expr, symtab_false) == 32


def test_value_bounds_builtin_predicate_unknown_explores_both_branches() -> None:
    symtab = _bootstrap_symtab(implemented=lambda name: None)
    expr = parse_expression("implemented?(ExtensionName::Q) ? 128 : 32")
    assert value_bounds.max_value(expr, symtab) == 128
    assert value_bounds.min_value(expr, symtab) == 32


def test_value_bounds_unsupported_operator_raises() -> None:
    symtab = _bootstrap_symtab()
    expr = parse_expression("5 % 2")
    with pytest.raises(IdlInternalError):
        value_bounds.max_value(expr, symtab)


def test_value_bounds_other_function_calls_raise_loudly() -> None:
    symtab = _bootstrap_symtab()
    expr = parse_expression("some_other_func(1) ? 1 : 2")
    for bound in (value_bounds.max_value, value_bounds.min_value):
        with pytest.raises(IdlTypeError, match="No symbol some_other_func"):
            bound(expr, symtab)


# ---------------------------------------------------------------------------
# _register_file_max_width against the real register files under
# spec/std/isa/register_file (F, V, X)
# ---------------------------------------------------------------------------


def _rf(name: str, register_length_body: str) -> _RegisterFileAdapter:
    record = _FakeRecord(name, {})
    record.data["register_length()"] = register_length_body
    return _RegisterFileAdapter(record)


def test_register_file_max_width_x_is_mxlen() -> None:
    mxlen_param = _ParameterAdapter(
        _FakeRecord("MXLEN", {"type": "integer", "maximum": 64}), value=64
    )
    symtab = _bootstrap_symtab(
        mxlen=64, global_vars=(_param_var(mxlen_param),), params=(mxlen_param,)
    )
    assert _register_file_max_width(_rf("X", "return MXLEN;"), symtab) == 64


def test_register_file_max_width_v_falls_back_to_vlen_schema() -> None:
    vlen_param = _ParameterAdapter(_FakeRecord("VLEN", {"type": "integer", "maximum": 0x10000}))
    symtab = _bootstrap_symtab(global_vars=(_param_var(vlen_param),), params=(vlen_param,))
    assert _register_file_max_width(_rf("V", "return VLEN;"), symtab) == 0x10000


@pytest.mark.parametrize(
    ("implemented", "expected"),
    [
        (lambda name: None, 128),  # bootstrap/unconfigured: explore both branches
        (lambda name: False, 32),  # Q and D both known-prohibited
        (lambda name: name == "Q", 128),
        (lambda name: name == "D", 64),
    ],
)
def test_register_file_max_width_f_nested_ternary(implemented, expected: int) -> None:
    symtab = _bootstrap_symtab(implemented=implemented)
    body = (
        "return implemented?(ExtensionName::Q) ? 128 : (implemented?(ExtensionName::D) ? 64 : 32);"
    )
    assert _register_file_max_width(_rf("F", body), symtab) == expected


def test_register_file_max_width_unknown_identifier_raises_type_error() -> None:
    symtab = _bootstrap_symtab()
    with pytest.raises(IdlTypeError):
        _register_file_max_width(_rf("BOGUS", "return SOME_UNKNOWN_PARAM;"), symtab)


def test_real_register_files_max_width_matches_known_values() -> None:
    root = REPOSITORY_ROOT / "spec/std/isa/register_file"
    bodies = {}
    for path in sorted(root.glob("*.yaml")):
        parsed = parse_yaml(path.read_text(), source=str(path))
        bodies[parsed.value["name"]] = parsed.value["register_length()"]

    mxlen_param = _ParameterAdapter(
        _FakeRecord("MXLEN", {"type": "integer", "maximum": 64}), value=64
    )
    vlen_param = _ParameterAdapter(_FakeRecord("VLEN", {"type": "integer", "maximum": 0x10000}))
    symtab = _bootstrap_symtab(
        mxlen=64,
        global_vars=(_param_var(mxlen_param), _param_var(vlen_param)),
        params=(mxlen_param, vlen_param),
        implemented=lambda name: None,
    )
    assert _register_file_max_width(_rf("X", bodies["X"]), symtab) == 64
    assert _register_file_max_width(_rf("F", bodies["F"]), symtab) == 128
    assert _register_file_max_width(_rf("V", bodies["V"]), symtab) == 0x10000


# ---------------------------------------------------------------------------
# idl_field_source (YAML -> IdlSource mapping)
# ---------------------------------------------------------------------------


def _corrupt_first_semicolon_line(value: str) -> tuple[str, int]:
    """Remove the first ``;`` found on some line of *value*; return (broken_text, line_index)."""
    body_lines = value.splitlines(keepends=True)
    target = next(i for i, line in enumerate(body_lines) if ";" in line)
    broken_lines = list(body_lines)
    broken_lines[target] = broken_lines[target].replace(";", "", 1)
    return "".join(broken_lines), target


def test_idl_field_source_plain_scalar_real_file() -> None:
    path = REPOSITORY_ROOT / "spec/std/isa/inst/I/addi.yaml"
    text = path.read_text()
    parsed = parse_yaml(text, source=str(path))
    span = parsed.sources.at("operation()")
    assert span is not None
    assert span.style is None  # plain scalar
    value = parsed.value["operation()"]

    source = idl_field_source(text, span, value, label=str(path))
    assert isinstance(source, IdlSource)
    assert source.text == value

    assert source.lineno(0) == span.start_line
    assert source.column(0) == span.start_column

    # `starting_offset` is still the real file byte offset of the value's
    # first character (used by `source_dict()`/documentation generation).
    lines = text.splitlines(keepends=True)
    file_offset = sum(len(line) for line in lines[: span.start_line - 1]) + (span.start_column - 1)
    assert source.starting_offset == file_offset

    # Sanity: that file line/column actually is the first char of the value
    # in the raw text.
    lines = text.splitlines()
    file_line = lines[span.start_line - 1]
    assert file_line[span.start_column - 1 :].startswith(value.splitlines()[0])


def test_idl_field_source_literal_block_scalar_real_file() -> None:
    path = REPOSITORY_ROOT / "spec/std/isa/csr/instret.yaml"
    text = path.read_text()
    parsed = parse_yaml(text, source=str(path))
    span = parsed.sources.at("sw_read()")
    assert span is not None
    assert span.style == "|"  # literal block scalar
    value = parsed.value["sw_read()"]

    source = idl_field_source(text, span, value, label=str(path))
    assert source.text == value

    # First content line of a literal block scalar is the line *after* the
    # `sw_read(): |` key line; content_line_0based == span.start_line exactly
    # (see riscv_udb.idl.yaml_source module docstring for why).
    lines = text.splitlines()
    first_content_line = lines[span.start_line]  # 0-based index == span.start_line
    assert first_content_line.strip() == value.splitlines()[0].strip()
    assert source.lineno(0) == span.start_line + 1


def test_idl_field_source_rejects_folded_style() -> None:
    text = "operation(): >\n  X[xd] = X[xs1];\n"
    parsed = parse_yaml(text, source="<synthetic>")
    span = parsed.sources.at("operation()")
    assert span is not None
    assert span.style == ">"
    with pytest.raises(UnsupportedYamlIdlStyle):
        idl_field_source(text, span, parsed.value["operation()"], label="<synthetic>")


def test_idl_field_source_rejects_quoted_style() -> None:
    text = 'operation(): "X[xd] = X[xs1];"\n'
    parsed = parse_yaml(text, source="<synthetic>")
    span = parsed.sources.at("operation()")
    assert span is not None
    assert span.style == '"'
    with pytest.raises(UnsupportedYamlIdlStyle):
        idl_field_source(text, span, parsed.value["operation()"], label="<synthetic>")


def test_idl_field_source_plain_scalar_parses_and_reports_correct_file_line() -> None:
    path = REPOSITORY_ROOT / "spec/std/isa/inst/I/addi.yaml"
    text = path.read_text()
    parsed = parse_yaml(text, source=str(path))
    span = parsed.sources.at("operation()")
    assert span is not None
    value = parsed.value["operation()"]
    source = idl_field_source(text, span, value, label=str(path))

    parse_function_body(value, source=source)
    # The parsed root's own source-derived line should equal the field's
    # real file line (a `X[xd] = ...` single-statement body starts exactly
    # where the value starts).
    assert source.lineno(0) == span.start_line


def test_idl_field_source_literal_scalar_syntax_error_reports_correct_file_line() -> None:
    path = REPOSITORY_ROOT / "spec/std/isa/csr/instret.yaml"
    text = path.read_text()
    parsed = parse_yaml(text, source=str(path))
    span = parsed.sources.at("sw_read()")
    assert span is not None
    value = parsed.value["sw_read()"]
    broken, _target = _corrupt_first_semicolon_line(value)
    source = idl_field_source(text, span, broken, label=str(path))

    # Ground truth for *which* line the parser lands on (the furthest failure
    # point isn't necessarily the corrupted line itself -- it's wherever
    # parsing can no longer continue, which may be a following line): parse
    # the same broken text standalone (`starting_line=0`) and shift by the
    # same amount `idl_field_source` shifts successful nodes by.
    with pytest.raises(IdlSyntaxError) as standalone:
        parse_function_body(broken)
    with pytest.raises(IdlSyntaxError) as excinfo:
        parse_function_body(broken, source=source)

    assert excinfo.value.line == standalone.value.line + span.start_line
    file_offset = source._pos_to_file_offset(excinfo.value.offset)
    file_line_start = text.rfind("\n", 0, file_offset) + 1
    assert excinfo.value.column == file_offset - file_line_start + 1


# ---------------------------------------------------------------------------
# _selection_matches version-requirement semantics
# ---------------------------------------------------------------------------


class _FakeSelection:
    def __init__(self, name: str, requirements) -> None:
        self.name = name
        self.requirements = requirements


class _FakeVersion:
    def __init__(self, version: str) -> None:
        self.version = version


class _FakeExtension:
    def __init__(self, versions) -> None:
        self.versions = [_FakeVersion(v) for v in versions]


class _FakeDatabase:
    def __init__(self, extensions: dict) -> None:
        self._extensions = extensions

    def extension(self, name: str) -> _FakeExtension:
        return self._extensions[name]


class _FakeCfgArch:
    def __init__(self, extensions: dict) -> None:
        self.database = _FakeDatabase(extensions)


def test_selection_matches_requires_requirement_string_not_bare_version() -> None:
    from riscv_udb.versions import VersionRequirement

    cfg_arch = _FakeCfgArch({"S": _FakeExtension(["1.9.1", "1.10.0", "1.11.0"])})
    selection = _FakeSelection("S", [VersionRequirement.parse("= 1.9.1")])

    # Bare "1.9.1" is not a valid requirement string. Check that `VersionRequirement.parse`
    # accepts the requirement form used by real IDL
    # (`implemented_version?(ExtensionName::S, "<= 1.9.1")`).
    assert _selection_matches(cfg_arch, selection, "S", "<= 1.9.1")
    assert not _selection_matches(cfg_arch, selection, "S", ">= 2.0.0")
    assert _selection_matches(cfg_arch, selection, "S", "= 1.9.1")


def test_selection_matches_name_mismatch_is_false() -> None:
    cfg_arch = _FakeCfgArch({"S": _FakeExtension(["1.9.1"])})
    selection = _FakeSelection("S", [])
    assert not _selection_matches(cfg_arch, selection, "U", None)


def test_selection_matches_no_version_query_ignores_version() -> None:
    cfg_arch = _FakeCfgArch({"S": _FakeExtension(["1.9.1"])})
    selection = _FakeSelection("S", [])
    assert _selection_matches(cfg_arch, selection, "S", None)


# ---------------------------------------------------------------------------
# Real ConfiguredArchitecture construction helper
# ---------------------------------------------------------------------------


def _build_cfg_arch(name: str):
    cfg = Configuration.load(REPOSITORY_ROOT / "cfgs" / f"{name}.yaml")
    overlays = [REPOSITORY_ROOT / "spec/custom/isa" / cfg.overlay] if cfg.overlay else []
    database = Database.from_path(
        REPOSITORY_ROOT / "spec/std/isa",
        schemas_path=REPOSITORY_ROOT / "spec/schemas",
        overlays=overlays,
    )
    return database.configure(cfg)


@cache
def _misa_compiler(mutable: tuple[str, ...]) -> ArchitectureCompiler:
    """Compile rv64-vector plus Q, where only the extensions in ``mutable`` have writable misa
    bits."""
    data = Configuration.load(REPOSITORY_ROOT / "cfgs/rv64-vector.yaml").to_dict()
    data["implemented_extensions"].append({"name": "Q", "version": "2.2.0"})
    for name in ("F", "D", "Q", "V"):
        data["params"][f"MUTABLE_MISA_{name}"] = name in mutable
    database = Database.from_path(
        REPOSITORY_ROOT / "spec/std/isa", schemas_path=REPOSITORY_ROOT / "spec/schemas"
    )
    cfg_arch = database.configure(Configuration(data))
    assert cfg_arch.check().status.value == "valid"
    return ArchitectureCompiler(cfg_arch)


def _misa_sw_write_results(
    mutable: tuple[str, ...], cleared: str | None, fields: tuple[str, ...]
) -> list[int]:
    """Write misa with D, F, Q, and V set, except ``cleared``, and return what each field in
    ``fields`` stores."""
    compiler = _misa_compiler(mutable)
    bits = {"D": 3, "F": 5, "Q": 16, "V": 21}
    written = sum(1 << bit for name, bit in bits.items() if name != cleared)
    results = []
    for name in fields:
        result = compiler.compile_field("misa", name, "sw_write(csr_value)", effective_xlen=64)
        result.symtab.get("csr_value").value = written
        results.append(result.return_value())
    return results


@pytest.mark.slow
@pytest.mark.parametrize(
    "mutable,cleared,expected",
    [
        (("F", "D", "Q", "V"), None, [1, 1, 1, 1]),
        (("F", "D", "Q", "V"), "F", [0, 0, 0, 0]),
        (("F", "D", "Q", "V"), "D", [1, 0, 0, 0]),
        # misa.F is read-only, so writing 0 to it keeps F set and must not clear D, Q, or V.
        (("D", "Q", "V"), "F", [1, 1, 1, 1]),
        (("D", "Q", "V"), "D", [1, 0, 0, 0]),
    ],
)
def test_misa_write_clears_extensions_that_depend_on_f_and_d(mutable, cleared, expected) -> None:
    assert _misa_sw_write_results(mutable, cleared, ("F", "D", "Q", "V")) == expected


@pytest.mark.slow
@pytest.mark.parametrize("name", ["_", "rv32", "rv64", "qc_iu"])
def test_idl_environment_builds_for_real_configs(name: str) -> None:
    cfg_arch = _build_cfg_arch(name)
    env = idl_environment(cfg_arch)
    assert env.name == name
    assert len(env.builtin_global_vars) > 0
    assert len(env.csrs) > 0
    assert {rf.name for rf in env.register_files} == {"F", "V", "X"}
    assert set(env.register_file_max_widths) == {"F", "V", "X"}
    assert symbol_table(cfg_arch) is not None


_SAMPLE_VERSION_REQS = ("= 1.0.0", ">= 2.0.0", "= 0.1.0", "> 1.9.1", "<= 1.9.1")
_RV32_64_BIT_SUPERVISOR_EXTENSIONS = frozenset(
    {"Sv39", "Sv48", "Sv57", "Svnapot", "Svpbmt", "Svrsw60t59b", "Svukte"}
)


@pytest.mark.slow
def test_rv32_sxlen_invariant_prohibits_64_bit_supervisor_extensions() -> None:
    cfg_arch = _build_cfg_arch("rv32")
    env = idl_environment(cfg_arch)
    for ext_name in sorted(_RV32_64_BIT_SUPERVISOR_EXTENSIONS):
        assert env.builtin_funcs.implemented(ext_name) is False
        for requirement in _SAMPLE_VERSION_REQS:
            assert env.builtin_funcs.implemented_version(ext_name, requirement) is False


@pytest.mark.parametrize("operator", ["*", "`*"])
def test_multiplication_minimum_includes_cross_products(operator):
    symtab = SymbolTable(
        IdlEnvironment(builtin_global_vars=(Var("a", BOOL_TYPE), Var("b", BOOL_TYPE)))
    )
    node = parse_expression(f"(a ? -4'sd2 : 4'sd3) {operator} (b ? -4'sd5 : 4'sd7)")
    node.type_check(symtab)
    if operator == "*":
        with pytest.warns(UserWarning, match="result is truncated from 21 to 5"):
            assert value_bounds.max_value(node, symtab) == 5
    else:
        assert value_bounds.max_value(node, symtab) == 21
    assert value_bounds.min_value(node, symtab) == (241 if operator == "`*" else 1)


@pytest.mark.parametrize(
    ("document", "line", "column"),
    [
        ("operation(): X[xd] = @;\n", 1, 22),
        ("operation(): |\n  X[xd] = @;\n", 2, 11),
        ("operation(): |\n    X[xd] = @;\n", 2, 13),
        ("operation(): |\n\n    X[xd] = @;\n", 3, 13),
    ],
)
def test_yaml_syntax_errors_identify_original_file_columns(document, line, column):
    parsed = parse_yaml(document, source="custom.yaml")
    value = parsed.value["operation()"]
    source = idl_field_source(
        document, parsed.sources.at("operation()"), value, label="custom.yaml"
    )
    with pytest.raises(IdlSyntaxError) as error:
        parse_function_body(value, source=source)
    assert (error.value.source, error.value.line, error.value.column) == (
        "custom.yaml",
        line,
        column,
    )


def _extension(name, *, requirements=None):
    return {
        "kind": "extension",
        "name": name,
        "versions": [
            {"version": "1.0.0", "state": "ratified"},
            {"version": "2.0.0", "state": "ratified"},
        ],
        **({"requirements": requirements} if requirements is not None else {}),
    }


def _parameter(name, schema):
    return {"kind": "parameter", "name": name, "definedBy": True, "schema": schema}


def _database(extra=None):
    return Database(
        {
            "ext/A.yaml": _extension("A"),
            "ext/B.yaml": _extension("B"),
            "param/MXLEN.yaml": _parameter("MXLEN", {"type": "integer", "enum": [32, 64]}),
            "param/FLAGS.yaml": _parameter(
                "FLAGS", {"type": "array", "items": {"type": "boolean"}, "maxItems": 8}
            ),
            **(extra or {}),
        }
    )


def _configuration(kind="fully configured", **changes):
    data = {
        "$schema": "config_schema.json#",
        "kind": "architecture configuration",
        "type": kind,
        "name": "adapter-regression",
        "description": "adapter regression",
        "params": {"MXLEN": 32},
    }
    data["implemented_extensions" if kind == "fully configured" else "mandatory_extensions"] = (
        [{"name": "A", "version": "1.0.0"}] if kind == "fully configured" else []
    )
    data.update(changes)
    data["params"] = {"FLAGS": [], **data["params"]}
    return Configuration(data)


def test_condition_bootstrap_is_symbolic_and_does_not_construct_solver(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("condition bootstrap called a configured architecture or solver")

    monkeypatch.setattr("riscv_udb.conditions.solver.ConditionSolver.__init__", forbidden)
    monkeypatch.setattr(
        "riscv_udb.architecture.configured.ConfiguredArchitecture.condition_presence", forbidden
    )
    database = _database()
    first = condition_symbol_table(database)
    second = condition_symbol_table(database)
    assert first.mxlen is None
    assert first.csr_hash == {}
    assert first.get("X") is None
    assert first.get("FLEN") is None
    assert first.get("MXLEN").value is None
    assert first.get("FLAGS").value is None
    assert first.get("FLAGS").type.kind is TypeKind.ARRAY
    assert first.get("MXLEN") is not second.get("MXLEN")
    first.get("MXLEN").value = 32
    assert second.get("MXLEN").value is None
    assert first.builtin_funcs.implemented("A") is None
    assert first.builtin_funcs.implemented_version("A", "= 1.0.0") is None
    assert first.builtin_funcs.implemented_csr(0x100) is None


@pytest.mark.parametrize(
    "name,arity", [("implemented?", 1), ("implemented_version?", 2), ("implemented_csr?", 1)]
)
def test_condition_bootstrap_registers_normal_function_type_signatures(name, arity):
    symtab = condition_symbol_table(_database())
    function = symtab.get(name)
    assert isinstance(function, FunctionType)
    assert function.func_def_ast.num_args() == arity
    args = {
        "implemented?": "ExtensionName::A",
        "implemented_version?": 'ExtensionName::A, "= 1.0.0"',
        "implemented_csr?": "0x100",
    }
    expression = parse_expression(f"{name}({args[name]})")
    assert function.return_type(expression.children, expression, symtab) is BOOL_TYPE
    argument_type = function.argument_type(0, expression.children, symtab, expression)
    if name == "implemented_csr?":
        assert argument_type.width == 12
    else:
        assert argument_type.enum_class is symtab.get("ExtensionName")
    expression.type_check(symtab)
    assert expression.type(symtab).kind is BOOL_TYPE.kind
    with pytest.raises(IdlValueUnknown):
        expression.value(symtab)


def test_condition_bootstrap_has_actual_xlen_signature_without_execution_state():
    table = condition_symbol_table(_database())
    function = table.get("xlen")
    assert isinstance(function, FunctionType)
    assert function.is_builtin
    assert function.num_args == 0
    assert parse_expression("xlen()").type(table).width == 8
    expression = parse_expression("xlen() == MXLEN")
    expression.type_check(table)
    with pytest.raises(IdlValueUnknown):
        parse_expression("xlen()").value(table)
    assert table.get("__effective_xlen") is None


def test_bounds_use_normal_call_value_when_compiler_semantics_are_available(monkeypatch):
    monkeypatch.setattr(FunctionCallExpression, "value", lambda node, symtab: False)
    table = condition_symbol_table(_database())
    expression = parse_expression("implemented?(ExtensionName::A) ? 128 : 4")
    assert value_bounds.max_value(expression, table) == 4


def test_bootstrap_reads_genuine_encoding_constant_but_does_not_specialize_other_globals():
    source = SourceText(
        "isa/globals.isa",
        "%version: 1.0\nU32 INSTR_ENC_SIZE = 16 `+ 24;\nBits<MXLEN> UNDEFINED_LEGAL;\n",
        "overlay[0]",
    )
    database = Database(_database().documents, idl_sources={"isa/globals.isa": source})
    symtab = condition_symbol_table(database)
    assert symtab.get("INSTR_ENC_SIZE").value == 40
    assert symtab.get("INSTR_ENC_SIZE").type.width == 32
    assert symtab.get("INSTR_ENC_SIZE").type.is_const
    assert symtab.get("UNDEFINED_LEGAL") is None
    assert symtab.get("MXLEN").value is None
    assert condition_symbol_table(_database()).get("INSTR_ENC_SIZE") is None


@pytest.mark.slow
def test_real_bootstrap_has_genuine_encoding_size_and_resource_safe_symbolic_arrays(monkeypatch):
    root = Path(__file__).resolve().parents[3]
    database = Database.from_path(root / "spec/std/isa", schemas_path=root / "spec/schemas")

    def forbidden(*args, **kwargs):
        raise AssertionError("condition bootstrap called a solver")

    monkeypatch.setattr("riscv_udb.conditions.solver.ConditionSolver.__init__", forbidden)
    symtab = condition_symbol_table(database)
    assert symtab.get("INSTR_ENC_SIZE").value == 32
    assert symtab.get("HPM_EVENTS").value is None
    assert symtab.get("HPM_EVENTS").type.kind is TypeKind.ARRAY
    assert symtab.get("FLEN") is None


def _csr(name, condition=True, *, address=0x100, length="XLEN", fields=None):
    return {
        "kind": "csr",
        "name": name,
        "definedBy": condition,
        "address": address,
        "priv_mode": "M",
        "length": length,
        "fields": fields or {},
    }


def _adapted_csrs(database, configuration=None):
    architecture = database.configure(configuration or _configuration())
    environment = idl_environment(architecture)
    return architecture, environment, {csr.name: csr for csr in environment.csrs}


def test_fields_use_parent_and_own_presence_and_unpinned_bases():
    own = {"extension": {"name": "B"}}
    database = _database(
        {
            "csr/parent.yaml": _csr(
                "parent",
                {"extension": {"name": "A"}},
                fields={
                    "COMMON": {"location": 0},
                    "ABSENT": {"location": 1, "definedBy": own},
                    "ONLY64": {"location": 63, "definedBy": {"xlen": 64}},
                },
            ),
            "csr/absent_parent.yaml": _csr(
                "absent_parent",
                own,
                fields={
                    "INHERITED": {"location": 0},
                    "OWN_TRUE": {"location": 1, "definedBy": True},
                },
            ),
            "csr/inherited64.yaml": _csr(
                "inherited64",
                {"xlen": 64},
                fields={
                    "INHERITED": {"location": 63},
                },
            ),
        }
    )
    _, _, csrs = _adapted_csrs(database)
    fields = {field.name: field for field in csrs["parent"].fields}
    assert fields["COMMON"].exists
    assert fields["COMMON"].defined_in_all_bases
    assert not fields["COMMON"].base32_only  # config MXLEN=32 is not an intrinsic base
    assert not fields["ABSENT"].exists
    assert not fields["ONLY64"].exists
    assert fields["ONLY64"].base64_only
    assert not fields["ONLY64"].defined_in_base32
    assert fields["ONLY64"].defined_in_base64
    assert all(not field.exists for field in csrs["absent_parent"].fields)
    assert csrs["inherited64"]._base == 64
    assert csrs["inherited64"].fields[0].base64_only


def test_partial_field_existence_means_possible_not_necessarily_mandatory():
    database = _database(
        {
            "csr/optional.yaml": _csr(
                "optional",
                {"extension": {"name": "A"}},
                fields={
                    "FIELD": {"location": 0, "definedBy": {"extension": {"name": "B"}}},
                },
            )
        }
    )
    _, _, csrs = _adapted_csrs(database, _configuration("partially configured"))
    assert csrs["optional"].fields[0].exists


def test_base_inference_includes_structural_extension_requirements():
    database = _database(
        {
            "ext/A.yaml": _extension("A", requirements={"xlen": 64}),
            "csr/restricted.yaml": _csr(
                "restricted",
                {"extension": {"name": "A"}},
                fields={
                    "FIELD": {"location": 63},
                },
            ),
        }
    )
    _, _, csrs = _adapted_csrs(database, _configuration("partially configured"))
    assert csrs["restricted"]._base == 64
    assert csrs["restricted"].fields[0].base64_only
    assert not csrs["restricted"].fields[0].exists


@pytest.mark.parametrize("mxlen", [32, 64])
def test_xlen_maximum_follows_possible_machine_width(mxlen):
    database = _database({"csr/c.yaml": _csr("c")})
    _, _, csrs = _adapted_csrs(database, _configuration(params={"MXLEN": mxlen}))
    assert csrs["c"].max_length == mxlen


def test_xlen_maximum_uses_supervisor_mode_when_machine_mode_is_absent():
    database = _database(
        {
            "ext/Sm.yaml": _extension("Sm"),
            "ext/S.yaml": _extension("S"),
            "param/SXLEN.yaml": _parameter(
                "SXLEN",
                {
                    "type": "array",
                    "items": {"type": "integer", "enum": [32, 64]},
                    "maxItems": 2,
                },
            ),
            "csr/c.yaml": _csr("c"),
        }
    )
    _, _, csrs = _adapted_csrs(
        database,
        _configuration(
            params={"MXLEN": 64, "SXLEN": [32]},
            implemented_extensions=[{"name": "S", "version": "1.0.0"}],
        ),
    )
    assert csrs["c"].max_length == 32


def test_csr_address_presence_is_a_disjunction_not_last_definition():
    database = _database(
        {
            "csr/a.yaml": _csr("a", {"extension": {"name": "A"}}),
            "csr/z.yaml": _csr("z", {"extension": {"name": "B"}}),
        }
    )
    _, env, _ = _adapted_csrs(database)
    assert env.builtin_funcs.implemented_csr(0x100) is True
    assert env.builtin_funcs.implemented_csr(0xFFF) is False


def test_csr_address_disjunction_can_be_mandatory_when_each_record_is_optional():
    condition = {"extension": {"name": "A"}}
    database = _database(
        {
            "csr/a.yaml": _csr("a", condition),
            "csr/z.yaml": _csr("z", {"not": condition}),
        }
    )
    _, env, _ = _adapted_csrs(database, _configuration("partially configured"))
    assert env.builtin_funcs.implemented_csr(0x100) is True
    assert env.builtin_funcs.implemented_csr(0xFFF) is False


def test_version_prohibition_does_not_invent_extension_absence():
    _, env, _ = _adapted_csrs(
        _database(),
        _configuration(
            "partially configured",
            prohibited_extensions=[{"name": "A", "version": "= 1.0.0"}],
        ),
    )
    assert env.builtin_funcs.implemented("A") is None
    assert env.builtin_funcs.implemented_version("A", "= 2.0.0") is None
    assert env.builtin_funcs.implemented_version("A", "= 1.0.0") is False
    assert env.builtin_funcs.implemented_version("A", "= 3.0.0") is False


def test_version_presence_accounts_for_solver_inferred_mandatory_choices():
    database = _database(
        {
            "ext/A.yaml": _extension("A", requirements={"extension": {"name": "B"}}),
        }
    )
    _, env, _ = _adapted_csrs(database)
    # In a partial config, A's requirement makes B mandatory even when not listed.
    partial = _configuration(
        "partially configured",
        mandatory_extensions=[{"name": "A", "version": "= 1.0.0"}],
    )
    _, env, _ = _adapted_csrs(database, partial)
    assert env.builtin_funcs.implemented("B") is True


def test_location_requires_valid_explicit_base_but_width_retains_nil_default():
    field = _CsrFieldAdapter("FIELD", {"location_rv32": "3-0", "location_rv64": "11-4"})
    with pytest.raises(ValueError, match="effective XLEN"):
        field.location()
    with pytest.raises(ValueError, match="effective XLEN"):
        field.location(128)
    assert field.location(32) == range(4)
    assert field.location(64) == range(4, 12)
    assert field.width(None) == 4
    assert field.width(64) == 8
    common = _CsrFieldAdapter("COMMON", {"location": 5})
    assert common.location() == common.location(32) == common.location(64) == range(5, 6)


def test_structural_csr_values_are_exact_and_dynamic_types_require_genuine_enum_metadata():
    database = _database(
        {
            "csr/constant.yaml": _csr(
                "constant",
                fields={
                    "FIELD": {"location": "4-1", "type": "RO", "reset_value": 3},
                },
            ),
            "csr/dynamic.yaml": _csr(
                "dynamic",
                fields={
                    "FIELD": {
                        "location": 0,
                        "type()": "return CsrFieldType::RO;",
                        "reset_value()": "return 1;",
                    },
                },
            ),
        }
    )
    _, _, csrs = _adapted_csrs(database)
    assert csrs["constant"].value == 6
    field = csrs["dynamic"].fields[0]
    with pytest.raises(IdlInternalError, match="Global CsrFieldType is missing"):
        field.type(None)
    assert field.reset_value == 1


def test_compiled_csr_field_results_are_computed_once_per_environment(monkeypatch):
    database = _database(
        {
            "csr/dynamic.yaml": _csr(
                "dynamic",
                fields={"FIELD": {"location": 0, "type": "RO", "reset_value()": "return 1;"}},
            ),
        }
    )
    _, _, csrs = _adapted_csrs(database)
    compiler = csrs["dynamic"]._bases.compiler
    calls = []
    original = compiler.compile_field

    def counting(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(compiler, "compile_field", counting)
    assert csrs["dynamic"].fields[0].reset_value == 1
    assert csrs["dynamic"].fields[0].reset_value == 1
    assert calls == [("dynamic", "FIELD", "reset_value()")]


def test_compiled_bodies_reuse_one_parse_but_return_independent_trees(monkeypatch):
    from riscv_udb.architecture.compiler import compile as idl_architecture

    database = _database(
        {
            "csr/dynamic.yaml": _csr(
                "dynamic",
                fields={"FIELD": {"location": 0, "type": "RO", "reset_value()": "return 1;"}},
            ),
        }
    )
    _, _, csrs = _adapted_csrs(database)
    compiler = csrs["dynamic"]._bases.compiler
    parses = []
    original = idl_architecture.parse_function_body

    def counting(*args, **kwargs):
        parses.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(idl_architecture, "parse_function_body", counting)
    first = compiler.compile_field("dynamic", "FIELD", "reset_value()")
    second = compiler.compile_field("dynamic", "FIELD", "reset_value()")
    assert len(parses) == 1
    assert first.ast is not second.ast
    assert first.ast.to_h() == second.ast.to_h()
    assert first.ast.parent is None
    for tree in (first.ast, second.ast):
        stack = [tree]
        while stack:
            node = stack.pop()
            for child in node.children:
                assert child.parent is node
                stack.append(child)
    assert not {id(node) for node in _nodes(first.ast)} & {id(node) for node in _nodes(second.ast)}


def _nodes(tree):
    stack = [tree]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(node.children)


def _real_architecture(name):
    root = Path(__file__).resolve().parents[3]
    configuration = Configuration.load(root / "cfgs" / f"{name}.yaml")
    overlays = [root / "spec/custom/isa" / configuration.overlay] if configuration.overlay else []
    return Database.from_path(
        root / "spec/std/isa", schemas_path=root / "spec/schemas", overlays=overlays
    ).configure(configuration)


def _csr_semantics(environment):
    csrs = {csr.name: csr for csr in environment.csrs}
    samples = {
        "mstatush": [],
        "scontext": [],
        "tselect": [],
        "mstatus": ["SXL", "MIE"],
        "satp": ["PPN"],
    }
    result = {}
    for csr_name, names in samples.items():
        csr = csrs[csr_name]
        fields = {}
        for field in csr.fields:
            if field.name not in names:
                continue
            try:
                field.location()
                requires_base = False
            except ValueError:
                requires_base = True
            bases = [base for base in (32, 64) if field.defined_in_base(base)]
            fields[field.name] = {
                "exists": field.exists,
                "base32": field.defined_in_base32,
                "base64": field.defined_in_base64,
                "all_bases": field.defined_in_all_bases,
                "widths": {str(base): field.width(base) for base in bases},
                "locations": {str(base): list(field.location(base)) for base in bases},
                "location_requires_base": requires_base,
            }
        result[csr_name] = {
            "base": csr._base,
            "length": csr.length(),
            "length32": csr.length(32),
            "length64": csr.length(64),
            "max_length": csr.max_length,
            "dynamic": csr.dynamic_length(),
            "fields": fields,
        }
    return result


@pytest.mark.slow
@pytest.mark.parametrize("name", ["_", "rv32", "rv64", "qc_iu"])
def test_real_csr_structural_regressions(name):
    env = idl_environment(_real_architecture(name))
    semantics = _csr_semantics(env)
    assert semantics["mstatush"]["base"] == 32
    assert semantics["mstatus"]["fields"]["SXL"]["base32"] is False
    assert semantics["mstatus"]["fields"]["SXL"]["base64"] is True
    assert semantics["satp"]["fields"]["PPN"]["location_requires_base"] is True
    if name in ("rv32", "qc_iu"):
        assert semantics["scontext"]["max_length"] == 32
        assert semantics["tselect"]["max_length"] == 32
        assert semantics["mstatus"]["fields"]["SXL"]["exists"] is False
    if name == "rv64":
        assert semantics["tselect"]["dynamic"] is False
