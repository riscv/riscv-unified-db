# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from riscv_udb import Configuration, Database
from riscv_udb.architecture.compiler.csrs import _CsrFieldAdapter
from riscv_udb.architecture.compiler.environment import symbol_table
from riscv_udb.architecture.compiler.globals import global_ast
from riscv_udb.cli.common import CliError
from riscv_udb.cli.generate import _hart_overlays
from riscv_udb.generators.cpp_hart import (
    CONFIG_ARTIFACTS,
    SHARED_ARTIFACTS,
    CppGenerationError,
    CppHartGenerator,
    RuntimeResources,
)
from riscv_udb.generators.cpp_hart.catalog import Catalog
from riscv_udb.generators.cpp_hart.context import Context
from riscv_udb.generators.cpp_hart.csrs import _csr_impl, _field_header, _reset_order
from riscv_udb.generators.cpp_hart.generator import (
    _unavailable,
    build_type,
)
from riscv_udb.generators.cpp_hart.resources import (
    renode_repl,
    standalone_cmake,
)

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).parent / "data" / "cpp_hart"
CLASS = re.compile(r"(?:class|struct)\s+(\w+)\s*(?::[^;{}]+)?\{")
INST = re.compile(r"class\s+(\w+_Inst)\s*:")
FIELD = re.compile(r"Bits\s*<\s*(\d+)\s*>\s+(\w+)\s*\([^)]*\)\s*const")


def interface(text, *, prefix):
    classes = sorted(
        {
            name
            for name in CLASS.findall(text)
            if name.startswith(prefix) or name.endswith("_Parameter")
        }
    )
    locations = list(INST.finditer(text))
    fields = {}
    for index, match in enumerate(locations):
        end = locations[index + 1].start() if index + 1 < len(locations) else len(text)
        fields[match.group(1)] = sorted(
            {(name, int(width)) for width, name in FIELD.findall(text[match.end() : end])}
        )
    return {"classes": classes, "decode_fields": fields}


@pytest.fixture(scope="module")
def database():
    return Database.from_path(ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas")


@pytest.fixture(scope="module")
def architecture(database):
    return database.configure(Configuration.load(FIXTURES / "cpp-smoke.yaml"))


@pytest.fixture(scope="module")
def plan(architecture):
    return CppHartGenerator([architecture], resources=RuntimeResources.from_path(ROOT)).plan()


def _contents(plan):
    return {str(file.path): file.content for file in plan.outputs}


def _native_resource_sources():
    backend = ROOT / "src/riscv_udb/generators/cpp_hart/runtime"
    sources = {Path("src/riscv_udb/generators/cpp_hart/runtime/CMakeLists.txt")}
    for directory, suffixes in (
        ("cpp/include/udb", {".hpp"}),
        ("c/include/udb", {".h"}),
        ("cpp/src", {".cpp"}),
        ("cpp/test", {".cmake", ".cpp", ".hpp"}),
        ("gdb", {".xml"}),
        ("renode", {".cs", ".repl", ".resc"}),
        ("cmake", {".cmake"}),
    ):
        sources.update(
            path.relative_to(ROOT)
            for path in (backend / directory).iterdir()
            if path.is_file() and path.suffix in suffixes
        )
    sources.update(
        Path(path)
        for path in (
            "LICENSE-BSD-3-Clause-Clear.txt",
            "LICENSE-MIT.txt",
            "LICENSE-CC-BY.txt",
            "NOTICE",
            "cfgs/rv64-riscv-tests.yaml",
            "tests/data/fp/directed/f32_fpgen_expanded.jsonl",
        )
    )
    return sources


def _expected_plan_paths(*config_names):
    paths = {str(output) for output, _, _, _ in RuntimeResources.from_path(ROOT).files()}
    paths.update(SHARED_ARTIFACTS)
    paths.add("include/udb/libhart_renode.h")
    paths.add("cpp-hart-manifest.json")
    for name in config_names:
        paths.update(f"include/udb/cfgs/{name}/{artifact}" for artifact in CONFIG_ARTIFACTS)
        paths.add(f"cfgs/{name}.json")
    return paths


def test_complete_artifact_set_and_provenance(plan):
    contents = _contents(plan)
    assert set(contents) == _expected_plan_paths("cpp-smoke")
    assert set(SHARED_ARTIFACTS) <= contents.keys()
    assert {f"include/udb/cfgs/cpp-smoke/{name}" for name in CONFIG_ARTIFACTS} <= contents.keys()
    assert {
        "CMakeLists.txt",
        "cmake/check_cxx.cmake",
        "include/udb/bits.hpp",
        "src/iss.cpp",
        "cfgs/cpp-smoke.json",
    } <= contents.keys()
    manifest = json.loads(contents["cpp-hart-manifest.json"])
    assert manifest["configurations"] == ["cpp-smoke"]
    assert manifest["unavailable"] == []
    assert set(manifest["outputs"]) == contents.keys() - {"cpp-hart-manifest.json"}
    for name, details in manifest["outputs"].items():
        assert details["sha256"] == hashlib.sha256(contents[name]).hexdigest()
    assert "schemas/config_schema.json" in manifest["inputs"]
    assert "cpp-smoke/idl/source/isa/globals.isa" in manifest["inputs"]
    assert all(
        str(dependency).startswith(".cpp_hart_inputs/")
        for file in plan.outputs
        for dependency in file.dependencies
    )


def test_safe_repeatable_writer(plan, tmp_path):
    changed = plan.apply(tmp_path)
    assert len(changed) == len(plan.outputs)
    assert plan.apply(tmp_path) == ()
    assert plan.apply(tmp_path, check=True) == ()
    path = tmp_path / "include/udb/enum.hxx"
    path.write_text("stale")
    assert path.relative_to(tmp_path) in plan.apply(tmp_path, check=True)
    assert path.read_text() == "stale"
    plan.apply(tmp_path)
    assert path.read_bytes() == _contents(plan)["include/udb/enum.hxx"]


def test_explicit_resources_are_byte_exact(plan):
    contents = _contents(plan)
    for output, original, _, _ in RuntimeResources.from_path(ROOT).files():
        if str(output) not in {"CMakeLists.txt", "renode/udb.repl"}:
            assert contents[str(output)] == original


def test_runtime_resources_match_native_copy_rule_and_cmake_references(plan):
    resources = tuple(RuntimeResources.from_path(ROOT).files())
    assert {Path(origin) for _, _, _, origin in resources} == _native_resource_sources()
    contents = _contents(plan)
    assert "test/bits-tests.cmake" in contents
    assert "test/bits_property.hpp" in contents
    references = {
        match
        for cmake, prefix, variable in (
            (contents["CMakeLists.txt"].decode(), "", "CMAKE_SOURCE_DIR"),
            (contents["test/bits-tests.cmake"].decode(), "test/", "CMAKE_CURRENT_LIST_DIR"),
        )
        for cmake in ("\n".join(line.split("#", 1)[0] for line in cmake.splitlines()),)
        for match in (
            prefix + path
            for path in re.findall(
                rf"\$\{{{variable}\}}/([A-Za-z0-9_./-]+\.(?:cmake|cpp|h|hpp))", cmake
            )
        )
    }
    assert references <= contents.keys()


def test_source_generation_is_offline(architecture, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("source generation attempted an external process")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    # No package discovery occurs when the caller supplies source architectures
    # and the declared resource root.
    from riscv_udb.generators.cpp_hart import resources

    monkeypatch.setattr(resources, "package_data_root", forbidden)
    generated = CppHartGenerator([architecture], resources=RuntimeResources.from_path(ROOT)).plan()
    assert len(generated.outputs) >= 70


def test_standalone_cmake_preserves_explicit_repository_override():
    original = (ROOT / "src/riscv_udb/generators/cpp_hart/runtime/CMakeLists.txt").read_bytes()
    text = standalone_cmake(original, ("rv32", "rv64")).decode()
    assert 'set(CONFIG_LIST "rv32;rv64")' in text
    assert 'if(NOT DEFINED UDB_ROOT OR UDB_ROOT STREQUAL "")' in text
    assert 'set(UDB_ROOT "${CMAKE_CURRENT_LIST_DIR}")' in text
    assert (
        ROOT / "src/riscv_udb/generators/cpp_hart/runtime/CMakeLists.txt"
    ).read_bytes() == original
    debug = standalone_cmake(original, ("rv32",), "Debug").decode()
    assert "SET(CMAKE_BUILD_TYPE Debug" in debug
    assert "IF(NOT CMAKE_BUILD_TYPE)" in debug
    with pytest.raises(CppGenerationError, match="Unrecognized"):
        standalone_cmake(b"not the declared CMake contract", ("rv32",))
    with pytest.raises(CppGenerationError, match="build-type"):
        standalone_cmake(
            original.replace(b"SET(CMAKE_BUILD_TYPE RelWithDebInfo", b"changed"), ("rv32",)
        )
    with pytest.raises(CppGenerationError, match="Unsupported"):
        standalone_cmake(original, ("rv32",), "../../escape")


def test_renode_example_is_bound_without_checkout_paths(plan):
    contents = _contents(plan)
    repl = contents["renode/udb.repl"].decode()
    script = contents["renode/udb.resc"].decode()
    assert 'modelType: "cpp-smoke"' in repl
    assert 'configFile: "cfgs/cpp-smoke.json"' in repl
    assert 'sharedLibrary: "build/libhart_renode.so"' in repl
    assert "worktrees/" not in repl
    assert "@$ORIGIN/UdbCpu.cs" in script
    assert "@$ORIGIN/udb.repl" in script
    assert "$bin?=$ORIGIN/program.elf" in script
    with pytest.raises(CppGenerationError, match="exactly one"):
        renode_repl(b'configFile: "cfgs/@UDB_CONFIG@.json"\n', "rv64")


def test_runtime_source_alias_is_rejected_before_writes(architecture, tmp_path):
    for _, content, _, origin in RuntimeResources.from_path(ROOT).files():
        target = tmp_path / origin
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    license_file = tmp_path / "LICENSE-BSD-3-Clause-Clear.txt"
    original = license_file.read_bytes()
    generator = CppHartGenerator([architecture], resources=RuntimeResources.from_path(tmp_path))
    with pytest.raises(CppGenerationError, match="aliases runtime source"):
        generator.generate(tmp_path)
    assert license_file.read_bytes() == original


def test_bundled_runtime_uses_checkout_in_tree():
    original = list(RuntimeResources.from_path(ROOT).files())
    assert list(RuntimeResources.bundled().files()) == original


def test_bundled_runtime_without_tests_is_independent_of_checkout(tmp_path, monkeypatch):
    from riscv_udb.generators.cpp_hart import resources

    data = tmp_path / "_data"
    original = {}
    for name, content, _, origin in RuntimeResources.from_path(ROOT).files():
        if str(name).startswith("test/") or str(origin) in resources.TEST_SUPPORT:
            continue
        original[name] = content
        target = data / origin
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    monkeypatch.setattr(resources, "package_data_root", lambda: data)
    copied = {name: content for name, content, _, _ in RuntimeResources.bundled().files()}
    assert copied == original


def test_dynamic_field_location_uses_accessible_privilege_modes(monkeypatch):
    from riscv_udb.architecture.compiler import environment as idl_environment

    class Parent:
        _cfg_arch = object()

        @staticmethod
        def modes_with_access():
            return ("M", "S")

    monkeypatch.setattr(
        idl_environment,
        "multi_xlen_in_mode",
        lambda architecture, mode: mode == "S",
    )
    assert _CsrFieldAdapter("field", {"location": None}, Parent()).dynamic_location()
    assert not _CsrFieldAdapter("field", {"location": "3-0"}, Parent()).dynamic_location()
    assert not _CsrFieldAdapter("field", {"location": None}).dynamic_location()


def test_csr_reset_order_collapses_cycles_deterministically():
    assert _reset_order(
        {
            "dependent": {"misa"},
            "misa": {"mstatus"},
            "mstatus": {"misa"},
            "independent": set(),
        }
    ) == ("independent", "misa", "mstatus", "dependent")


def test_fixed_length_csr_is_laid_out_at_its_own_xlen(database):
    """In rv64 only MXLEN is known, so the possible XLENs are 32 and 64. The M-mode CSRs of
    length MXLEN still have their 64-bit layout."""
    context = Context(database.configure(Configuration.load("rv64")))
    assert context.xlens == (32, 64)
    csrs = {record.name: (record, csr) for record, csr in context.csrs}
    for name, field_name in (("mepc", "PC"), ("pmpaddr1", "ADDR")):
        record, csr = csrs[name]
        fields = context.fields(record, csr)
        field = next(field for field in fields if field.name == field_name)
        header = _field_header(context, record, csr, field)
        impl = _csr_impl(context, record, csr, fields)
        assert "m_location(63, 0)" in header
        assert "m_value = value & 0xffffffffffffffff_b;" in header
        assert f"m_{field_name}._hw_write(value.template extract<63, 0>());" in impl
    record, csr = csrs["pmpaddr1"]
    impl = _csr_impl(context, record, csr, context.fields(record, csr))
    assert "View<64> csr_value(value);" in impl
    assert "View<32>" not in impl


def test_configuration_overlays_apply_only_to_declaring_configuration(tmp_path):
    overlay_data = Configuration.load("rv32").to_dict()
    overlay_data["name"] = "with-overlay"
    overlay_data["arch_overlay"] = "example"
    configs = (Configuration(overlay_data), Configuration.load("rv64"))
    example = tmp_path / "example"
    assert _hart_overlays(configs, [example]) == [(example,), (example,)]
    with pytest.raises(CliError, match="missing --overlay"):
        _hart_overlays(configs, [])
    with pytest.raises(CliError, match="unused --overlay"):
        _hart_overlays((configs[0],), [example, tmp_path / "other"])


def test_cli_passes_cpp_hart_options(tmp_path, monkeypatch):
    import riscv_udb.cli
    from riscv_udb.cli import generate

    loads, calls = [], []

    class FakeDatabase:
        def configure(self, configuration):
            return configuration.name

    def load_database(state, *, overlays, progress):
        loads.append(overlays)
        return FakeDatabase()

    def generate_cpp_hart(architectures, output_dir, **options):
        calls.append((architectures, output_dir, options))
        return ()

    monkeypatch.setattr(generate, "load_database", load_database)
    monkeypatch.setattr(generate.generators, "generate_cpp_hart", generate_cpp_hart)
    output = tmp_path / "generated"
    overlay = tmp_path / "overlay"
    arguments = ["--overlay", str(overlay), "generate", "cpp-hart", "-c", "rv32", "-c", "rv64"]
    arguments += ["--build-name", "both", "--build-type", "Debug", "-o", str(output), "--check"]
    assert riscv_udb.cli.main(arguments) == 0
    assert loads == [(overlay,)]
    assert calls == [
        (
            ["rv32", "rv64"],
            output,
            {"build_name": "both", "build_type": "Debug", "runtime_root": None, "check": True},
        )
    ]


def test_invalid_or_missing_inputs_are_explicit(architecture, tmp_path):
    resources = RuntimeResources.from_path(ROOT)
    with pytest.raises(TypeError):
        CppHartGenerator([], resources=resources)
    with pytest.raises(CppGenerationError, match="unique"):
        CppHartGenerator([architecture, architecture], resources=resources, build_name="both")
    with pytest.raises(CppGenerationError, match="Missing explicit"):
        RuntimeResources.from_path(tmp_path / "absent")
    with pytest.raises(CppGenerationError, match="lack"):
        tuple(RuntimeResources.from_path(tmp_path).files())
    with pytest.raises(CppGenerationError, match="Invalid C\\+\\+"):
        CppHartGenerator([architecture], resources=resources, build_name="../../escape")
    with pytest.raises(CppGenerationError, match="Build type"):
        CppHartGenerator([architecture], resources=resources, build_type="weird")
    assert build_type("FAST_DEBUG") == "RelWithDebInfo"
    assert build_type("asan") == "Asan"


def interface_json(value):
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def test_instruction_field_interfaces(plan, architecture, golden):
    observed = interface(
        _contents(plan)["include/udb/cfgs/cpp-smoke/inst.hxx"].decode(), prefix="CppSmoke_"
    )
    expected = {
        f"CppSmoke_{record.name.replace('.', '_').capitalize()}_Inst"
        for record in architecture.possible_instructions
    }
    assert set(observed["classes"]) == expected
    golden(FIXTURES / "cpp-smoke-inst-interface.json", interface_json(observed["decode_fields"]))


def _cpp_name(name):
    return name.replace(".", "_").capitalize()


def test_shared_and_csr_class_interfaces(plan, database, architecture):
    """Each parameter, possible CSR, existing field, and IDL struct gets one class."""
    contents = _contents(plan)

    def classes(path):
        return set(interface(contents[path].decode(), prefix="CppSmoke_")["classes"])

    table = symbol_table(architecture)
    csrs = set()
    for csr in architecture.possible_csrs:
        csrs.add(f"CppSmoke_{_cpp_name(csr.name)}_Csr")
        csrs.update(
            f"CppSmoke_{_cpp_name(csr.name)}_{_cpp_name(field.name)}_Field"
            for field in table.csr_hash[csr.name].fields
            if field.exists
        )
    cfg = "include/udb/cfgs/cpp-smoke"
    assert classes("include/udb/db_data.hxx") == {
        f"{parameter.name}_Parameter" for parameter in database.parameters
    }
    assert classes(f"{cfg}/csrs.hxx") == csrs
    assert classes(f"{cfg}/structs.hxx") == {
        f"CppSmoke_{struct.name}_Struct" for struct in global_ast(database).structs
    }
    assert classes(f"{cfg}/hart.hxx") == {"CppSmoke_Hart"}
    assert classes(f"{cfg}/csr_container.hxx") == {"CppSmoke_CsrContainer"}


def test_catalog_shares_parameter_definitions_across_full_and_partial(database, architecture):
    other = database.configure(Configuration.load("rv32"))
    first = Context(architecture)
    second = Context(other)
    shared = Catalog([first, second])
    assert len(shared.parameters) == len(first.parameters)
    assert [enum.name for enum in shared.enum_types] == [
        enum.name for enum in Catalog([first]).enum_types
    ]


def test_multiple_real_configurations_share_artifacts_without_namespace_aliasing(
    database, architecture, tmp_path
):
    data = architecture.configuration.to_dict()
    data["name"] = "cpp-second"
    second = database.configure(Configuration(data))
    generator = CppHartGenerator(
        [architecture, second], resources=RuntimeResources.from_path(ROOT), build_name="both"
    )
    plan = generator.plan()
    contents = _contents(plan)
    assert set(contents) == _expected_plan_paths("cpp-smoke", "cpp-second")
    for name in ("cpp-smoke", "cpp-second"):
        assert {f"include/udb/cfgs/{name}/{file}" for file in CONFIG_ARTIFACTS} <= contents.keys()
    factory = contents["include/udb/hart_factory.hxx"].decode()
    assert "CppSmoke_Hart" in factory and "CppSecond_Hart" in factory
    manifest = json.loads(contents["cpp-hart-manifest.json"])
    assert manifest["configurations"] == ["cpp-smoke", "cpp-second"]
    assert manifest["unavailable"] == []
    plan.apply(tmp_path)
    assert (tmp_path / "cfgs/cpp-second.json").is_file()


def test_mixed_full_width_configurations_preserve_per_hart_width(database, architecture, tmp_path):
    data = architecture.configuration.to_dict()
    data["name"] = "cpp-wide"
    data["params"].update(MXLEN=64, MTVAL_WIDTH=64, PHYS_ADDR_WIDTH=56)
    wide = database.configure(Configuration(data))
    plan = CppHartGenerator(
        [architecture, wide], resources=RuntimeResources.from_path(ROOT), build_name="widths"
    ).plan()
    contents = _contents(plan)
    assert set(contents) == _expected_plan_paths("cpp-smoke", "cpp-wide")
    manifest = json.loads(contents["cpp-hart-manifest.json"])
    assert manifest["configurations"] == ["cpp-smoke", "cpp-wide"]
    assert manifest["unavailable"] == []
    for name, mxlen in (("cpp-smoke", 32), ("cpp-wide", 64)):
        hart = contents[f"include/udb/cfgs/{name}/hart.hxx"].decode()
        assert f"static constexpr unsigned MXLEN = {mxlen};" in hart
        assert "using XReg = Bits<MXLEN>" in hart
        config = json.loads(contents[f"cfgs/{name}.json"])
        assert config["params"]["MXLEN"] == mxlen
    plan.apply(tmp_path)


def test_real_configuration_namespace_collisions_are_rejected(database, architecture):
    first_data = architecture.configuration.to_dict()
    second_data = dict(first_data)
    first_data["name"] = "cpp-collision"
    second_data["name"] = "cpp_collision"
    first = database.configure(Configuration(first_data))
    second = database.configure(Configuration(second_data))
    generator = CppHartGenerator(
        [first, second], resources=RuntimeResources.from_path(ROOT), build_name="both"
    )
    with pytest.raises(CppGenerationError, match="collide"):
        generator.plan()


@pytest.mark.parametrize(("selector", "count"), [("_", 22), ("rv32", 11), ("rv64", 22)])
def test_genuine_unavailable_operations_retain_configuration_attribution(database, selector, count):
    context = Context(database.configure(Configuration.load(selector)))
    for instruction in context.instructions:
        if "operation()" in instruction.instruction:
            continue
        for xlen in context.xlens:
            if (instruction.name, xlen) in context.encodings:
                assert context.operation(instruction.name, xlen) is None
    assert len(context.unavailable) == count
    observed = _unavailable([context])
    assert len(observed) == count
    for item in observed:
        assert item["configuration"] == selector
        assert item["behavior"] == "operation()"
        assert item["source"].endswith("#/operation()")


def test_csr_field_compilation_is_cached_per_semantic_context(architecture, monkeypatch):
    context = Context(architecture)
    original = context.compiler.compile_field
    calls = []

    def compile_field(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(context.compiler, "compile_field", compile_field)
    csr, field = next(
        (record.name, field.name)
        for record, descriptor in context.csrs
        for field in context.fields(record, descriptor)
        if field.defined_in_base(32) and "reset_value()" in record["fields"][field.name]
    )
    first = context.field_body(csr, field, "reset_value()", 32)
    first_text = first.cpp()
    second = context.field_body(csr, field, "reset_value()", 32)
    assert second is first
    assert second.cpp() == first_text
    assert len(calls) == 1


def test_real_partial_function_enum_cast_is_native_source(database):
    context = Context(database.configure(Configuration.load("rv32")))
    definition = context.table.get("canonical_gpaddr?").func_def_ast
    _, body = context.function(definition)
    text = body.cpp()
    assert "SatpMode{" in text
    assert "UserTypeName(" not in text
    assert "IdlSource(" not in text
