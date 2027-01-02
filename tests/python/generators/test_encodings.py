# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The encoding selection and the C, SystemVerilog, and Go formats."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from riscv_udb import Database
from riscv_udb.generators import generate_encoding
from riscv_udb.generators.encodings import (
    Encoding,
    EncodingGeneratorError,
    Encodings,
    exception_names,
    format_c,
    format_go,
    format_sv,
    macro,
    select,
)

FIXTURES = Path(__file__).parent / "data/encodings"


@pytest.fixture(scope="module")
def database():
    return Database.bundled()


@pytest.fixture
def output_dir():
    path = Path("gen/test-encodings") / str(uuid4())
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path)


def instruction(name="sample", match="0000000----------000-----0110011", **fields):
    return {
        "kind": "instruction",
        "name": name,
        "encoding": {
            "match": match,
            "variables": [{"name": "x", "location": "24-15"}, {"name": "rd", "location": "11-7"}],
        },
        **fields,
    }


def small(*instructions, csrs=(), extensions=(), requirements=None):
    """Return a small database. *requirements* maps an extension name to its requirements."""
    requirements = requirements or {}
    return Database(
        {
            **{f"inst/{row['name']}.yaml": row for row in instructions},
            **{f"csr/{row['name']}.yaml": {"kind": "csr", **row} for row in csrs},
            **{
                f"ext/{name}.yaml": {
                    "kind": "extension",
                    "name": name,
                    "versions": [{"version": "1.0"}],
                    **({"requirements": requirements[name]} if name in requirements else {}),
                }
                for name in extensions
            },
        }
    )


def names(content: Encodings) -> list[str]:
    return [item.name for item in content.instructions]


SLICE_INSTRUCTIONS = ("add", "addi", "lui", "c.addi", "vadd.vv")
SLICE_CSRS = ("mstatus", "cycle")


def test_formats_golden(database, golden):
    """The format of each output, on a small real slice."""
    content = select(database)
    content = Encodings(
        tuple(item for item in content.instructions if item.name in SLICE_INSTRUCTIONS),
        tuple(item for item in content.csrs if item[0] in SLICE_CSRS),
        content.exceptions,
    )
    assert [item.name for item in content.instructions] == sorted(SLICE_INSTRUCTIONS)
    golden(FIXTURES / "slice.h", format_c(content))
    golden(FIXTURES / "slice.svh", format_sv(content))
    golden(FIXTURES / "slice.go", format_go(content))


def _bits(match: str) -> tuple[int, int]:
    value = int(match.replace("-", "0"), 2)
    mask = int("".join("0" if bit == "-" else "1" for bit in match), 2)
    return value, mask


def _yaml_encodings(database) -> dict[str, tuple[int, int]]:
    """Return MATCH and MASK for each instruction, from its YAML ``encoding``."""
    expected = {}
    for record in database.instructions:
        raw = record["encoding"]
        if "match" in raw:
            expected[record.name] = _bits(raw["match"])
            continue
        rv64 = raw.get("RV64", {}).get("match")
        rv32 = raw.get("RV32", {}).get("match")
        if rv64 is not None:
            expected[record.name] = _bits(rv64)
        if rv32 is not None and rv32 != rv64:
            expected[f"{record.name}_rv32"] = _bits(rv32)
    return expected


def test_every_c_match_and_mask_follows_the_yaml(database):
    header = generate_encoding(database, "c")
    matches = dict(re.findall(r"#define MATCH_(\w+) (0x[0-9a-f]+)", header))
    masks = dict(re.findall(r"#define MASK_(\w+) (0x[0-9a-f]+)", header))
    expected = _yaml_encodings(database)
    assert {macro(name) for name in expected} == set(matches) == set(masks)
    for name, (value, mask) in expected.items():
        assert int(matches[macro(name)], 16) == value, name
        assert int(masks[macro(name)], 16) == mask, name


@pytest.mark.parametrize("xlen", [32, 64])
def test_extension_filter_selects_only_those_extensions(database, xlen):
    content = select(database, xlen=xlen, extensions=["A", "M,Zicsr"])
    selected = {item.name for item in content.instructions}
    assert {"amoadd.w", "lr.w", "mul", "divu", "csrrw", "csrrci"} <= selected
    assert not selected & {"add", "addi", "c.addi", "vadd.vv", "fadd.s"}
    assert ("mulw" in selected) == (xlen == 64)
    assert ("amoadd.d" in selected) == (xlen == 64)
    assert content.csrs == ()


def test_exception_names_keep_first_name_of_each_number():
    codes = (("First / named-cause", 3), ("One", 1), ("Second", 3))
    assert exception_names(codes) == (("one", 1), ("first___named_cause", 3))


def test_extension_filter_uses_the_names_in_defined_by():
    """An extension also selects the extensions in the ``allOf`` of its requirements."""
    database = small(
        instruction("one", definedBy={"extension": {"name": "A"}}),
        instruction("two", definedBy={"allOf": [{"extension": {"name": "B"}}, {"xlen": 64}]}),
        instruction("three"),
        instruction("four", definedBy={"extension": {"name": "Zfour"}}),
        instruction("five", definedBy={"extension": {"name": "Zfive"}}),
        extensions=("A", "B", "Zfour", "Zfive"),
        requirements={
            "B": {"extension": {"name": "Zfour"}},
            "A": {"extension": {"anyOf": [{"name": "Zfive"}, {"name": "B"}]}},
        },
    )
    assert names(select(database)) == ["five", "four", "one", "three", "two"]
    assert names(select(database, extensions=["A"])) == ["one"]
    assert names(select(database, extensions=["B"])) == ["four", "two"]
    assert names(select(database, extensions=["A,B"])) == ["four", "one", "two"]
    assert names(select(database, extensions=[])) == []


@pytest.mark.parametrize("xlen", [32, 64, None])
def test_defined_by_limits_the_xlen(xlen):
    content = select(small(instruction(definedBy={"xlen": 64})), xlen=xlen)
    assert names(content) == ([] if xlen == 32 else ["sample"])


def test_rv32_branch_gets_a_suffix_only_with_both_xlens():
    row = instruction("shift")
    row["definedBy"] = {"xlen": 32}
    row["encoding"] = {"RV32": row["encoding"]}
    database = small(row)
    assert names(select(database)) == ["shift_rv32"]
    assert names(select(database, xlen=32)) == ["shift"]
    assert names(select(database, xlen=64)) == []


def test_selection_errors():
    with pytest.raises(EncodingGeneratorError, match="XLEN"):
        select(small(), xlen=128)
    with pytest.raises(EncodingGeneratorError, match="collision"):
        select(small(instruction("sample"), instruction("SAMPLE")))
    with pytest.raises(EncodingGeneratorError, match="collision"):
        select(small(instruction("a.b"), instruction("a_b")))


def test_c_has_spike_field_masks_and_sv_pads_compressed_encodings():
    content = Encodings((Encoding("c.test", "000------------1"),), ())
    header = format_c(content)
    assert "#define MATCH_C_TEST 0x1\n#define MASK_C_TEST 0xe001\n" in header
    assert "#define INSN_FIELD_IMM_S 0xfe000000  /* 31-25 */\n" in header
    assert "32'b????????????????000????????????1" in format_sv(content)


def test_c_sv_and_go_have_the_same_content():
    content = Encodings(
        (Encoding("add", "0000000----------000-----0110011"),),
        (("mstatus", 0x300),),
        (("breakpoint", 3),),
    )
    header, package, go = format_c(content), format_sv(content), format_go(content)
    assert "#define MATCH_ADD 0x33\n#define MASK_ADD 0xfe00707f\n" in header
    assert "#define CSR_MSTATUS 0x300\n" in header
    assert 'DECLARE_CAUSE("breakpoint", CAUSE_BREAKPOINT)\n' in header
    assert "ADD         = 32'b0000000??????????000?????0110011;" in package
    assert "CSR_MSTATUS = 12'h300;" in package
    assert "CAUSE_BREAKPOINT = 6'h03;" in package
    assert "case AADD:\n    return &inst{ 0x33, 0x0, 0x0, 0x0, 0, 0x0 }\n" in go
    assert '0x300 : "MSTATUS",' in go
    assert '0x3 : "BREAKPOINT",' in go


def test_go_csr_field_is_signed():
    go = format_go(Encodings((Encoding("negative", "1111111----------000-----1110011"),), ()))
    assert "return &inst{ 0x73, 0x0, 0x0, 0x0, -32, 0x7f }" in go
    assert "\treturn nil\n" in go


def test_format_limits():
    one = (Encoding("one", "0" * 32),)
    with pytest.raises(EncodingGeneratorError, match="package identifier"):
        format_sv(Encodings(one, ()), "bad-package")
    with pytest.raises(EncodingGeneratorError, match="12 bits"):
        format_sv(Encodings(one, (("wide", 0x1000),)))
    with pytest.raises(EncodingGeneratorError, match="6 bits"):
        format_sv(Encodings(one, (), (("wide", 64),)))
    with pytest.raises(EncodingGeneratorError, match="16- or 32-bit"):
        format_sv(Encodings((Encoding("long", "0" * 48),), ()))
    with pytest.raises(EncodingGeneratorError, match="uint16"):
        format_go(Encodings(one, (("wide", 0x10000),)))
    with pytest.raises(EncodingGeneratorError, match="collision"):
        format_go(Encodings((Encoding("a.b", "0" * 32), Encoding("ab", "0" * 32)), ()))
    with pytest.raises(EncodingGeneratorError, match="uint8"):
        format_go(Encodings(one, (), (("wide", 256),)))
    assert "#define CSR_WIDE 0x1000" in format_c(Encodings(one, (("wide", 0x1000),)))


def _udb(*arguments: str):
    from typer.testing import CliRunner

    from riscv_udb.cli import app

    return CliRunner().invoke(app, list(arguments))


def _one_instruction_isa(output_dir: Path, match: str = "00000000000000000000000000000001") -> Path:
    isa = output_dir / "isa/inst"
    isa.mkdir(parents=True)
    (isa / "one.yaml").write_text(f"kind: instruction\nname: one\nencoding:\n  match: '{match}'\n")
    return isa.parent


def test_cli_applies_overlays(output_dir):
    isa = _one_instruction_isa(output_dir)
    overlay = output_dir / "overlay/inst"
    overlay.mkdir(parents=True)
    (overlay / "one.yaml").write_text("encoding:\n  match: '00000000000000000000000000000011'\n")
    output = output_dir / "encoding.h"
    args = ["--database", str(isa), "--overlay", str(overlay.parent)]
    result = _udb(*args, "generate", "encoding", "-o", str(output))
    assert result.exit_code == 0, result.output
    assert "#define MATCH_ONE 0x3\n" in output.read_text()


def test_cli_names_the_sv_package_after_the_output_file(output_dir):
    isa = _one_instruction_isa(output_dir)
    output = output_dir / "nested/custom.svh"
    result = _udb(
        "--database", str(isa), "generate", "encoding", "--format", "sv", "-o", str(output)
    )
    assert result.exit_code == 0, result.output
    assert output.read_text().startswith("/* Automatically generated by UDB */\npackage custom;\n")


def test_cli_failure_does_not_replace_existing_output(output_dir):
    isa = _one_instruction_isa(output_dir, match="invalid")
    output = output_dir / "existing.h"
    output.write_bytes(b"keep")
    result = _udb("--database", str(isa), "generate", "encoding", "-o", str(output))
    assert result.exit_code == 2
    assert output.read_bytes() == b"keep"
    assert "match must be" in result.stderr


def test_cli_write_failure_is_explicit(output_dir):
    isa = _one_instruction_isa(output_dir)
    result = _udb("--database", str(isa), "generate", "encoding", "-o", str(output_dir))
    assert result.exit_code == 2
    assert "cannot write" in result.stderr


def test_select_includes_zero_address_csrs():
    db_direct = small(
        csrs=(
            {"name": "zero_direct", "address": 0x000},
            {"name": "nonzero", "address": 0x001},
            {"name": "unaddressed"},
        )
    )
    assert select(db_direct).csrs == (("zero_direct", 0), ("nonzero", 1))

    db_indirect = small(
        csrs=(
            {"name": "zero_indirect", "indirect_address": 0x0},
            {"name": "nonzero", "address": 0x001},
            {"name": "unaddressed"},
        )
    )
    assert select(db_indirect).csrs == (("zero_indirect", 0), ("nonzero", 1))


def test_zero_address_csr_appears_in_c_sv_and_go_outputs():
    db_direct = small(
        csrs=(
            {"name": "zero_direct", "address": 0x000},
            {"name": "nonzero", "address": 0x001},
            {"name": "unaddressed"},
        )
    )
    c_out = generate_encoding(db_direct, "c")
    assert "#define CSR_ZERO_DIRECT 0x0\n" in c_out
    assert "DECLARE_CSR(zero_direct, CSR_ZERO_DIRECT)\n" in c_out
    assert "#define CSR_NONZERO 0x1\n" in c_out
    assert "unaddressed" not in c_out.lower()

    sv_out = generate_encoding(db_direct, "sv")
    assert re.search(r"CSR_ZERO_DIRECT\s+=\s+12'h000;", sv_out)
    assert re.search(r"CSR_NONZERO\s+=\s+12'h001;", sv_out)
    assert "unaddressed" not in sv_out.lower()

    go_out = generate_encoding(db_direct, "go")
    assert '0x0 : "ZERO_DIRECT",' in go_out
    assert '0x1 : "NONZERO",' in go_out
    assert "unaddressed" not in go_out.lower()

    db_indirect = small(csrs=({"name": "zero_indirect", "indirect_address": 0x0},))
    assert "#define CSR_ZERO_INDIRECT 0x0\n" in generate_encoding(db_indirect, "c")
