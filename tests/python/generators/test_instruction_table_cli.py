# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import json
from pathlib import Path

import pytest

from udb.cli import main

FIXTURES = Path(__file__).parent / "data/instruction_table"


@pytest.fixture
def table_inputs(tmp_path):
    source = tmp_path / "isa"
    inst = source / "inst" / "demo.yaml"
    inst.parent.mkdir(parents=True)
    data = {
        "kind": "instruction",
        "name": "demo",
        "encoding": {"match": "1--0", "variables": [{"name": "x", "location": "2-1"}]},
    }
    inst.write_text(json.dumps(data), encoding="utf-8")
    args = ["--database", str(source), "generate", "instruction-table"]
    return inst, data, args


def test_cli_custom_database_and_overlay(table_inputs, tmp_path, capsys):
    _, _, args = table_inputs
    assert main(args) == 0
    assert capsys.readouterr().out.endswith("demo common 1<3|0<0 x=2-1\n")
    overlay = tmp_path / "overlay/inst"
    overlay.mkdir(parents=True)
    (overlay / "demo.yaml").write_text('encoding:\n  match: "0--1"\n', encoding="utf-8")
    assert main(["--overlay", str(overlay.parent), *args]) == 0
    assert capsys.readouterr().out.endswith("demo common 0<3|1<0 x=2-1\n")


def test_cli_validates_before_overwriting_output(table_inputs, tmp_path, capsys):
    inst, data, args = table_inputs
    output = tmp_path / "table.txt"
    output.write_bytes(b"existing output\n")
    data["encoding"]["variables"][0]["location"] = "9-1"
    inst.write_text(json.dumps(data), encoding="utf-8")
    assert main([*args, "-o", str(output)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "inst/demo.yaml" in captured.err and "location" in captured.err
    assert output.read_bytes() == b"existing output\n"


def test_cli_output_creates_missing_parent(table_inputs, tmp_path):
    _, _, args = table_inputs
    output = tmp_path / "missing/table.txt"
    assert main([*args, "-o", str(output)]) == 0
    assert output.is_file()
