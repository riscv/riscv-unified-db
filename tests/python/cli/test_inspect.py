# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The ``riscv-udb inspect`` report commands."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from riscv_udb import Configuration
from riscv_udb.cli import app
from riscv_udb.cli.reports import InstructionMatcher

from .test_query_matching import small_database

FIXTURES = Path(__file__).parent / "data/query_reports"
ROOT = Path(__file__).parents[3]
RUNNER = CliRunner()


def invoke(*arguments: str):
    return RUNNER.invoke(app, list(arguments))


@pytest.fixture
def small_architecture(monkeypatch):
    architecture = small_database().configure(Configuration.load("_"))
    monkeypatch.setattr(
        "riscv_udb.cli.query.load_architecture", lambda state, config, progress=None: architecture
    )
    return architecture


def test_dispatch_output_file_and_semantics(small_architecture, tmp_path):
    result = invoke("inspect", "encoding", "1", "--width", "16")
    assert result.exit_code == 0
    assert result.stdout == InstructionMatcher(small_architecture).match(1, width=16).render()
    result = invoke("inspect", "parameter", "missing")
    assert result.exit_code == 1
    assert result.stdout == "Could not find parameter named missing\n"
    result = invoke("inspect", "csr", "missing")
    assert result.exit_code == 1
    assert result.stdout == "Could not find a CSR named 'missing'\n"
    output = tmp_path / "names.txt"
    assert invoke("inspect", "extensions", "-o", str(output)).exit_code == 0
    assert output.read_bytes() == b"I\nX\n"
    result = invoke("inspect", "parameters", "-e", "NoSuchExtension", "-f", "json")
    assert result.exit_code == 0 and result.stdout == "[]\n"


def test_missing_config_and_malformed_encoding_are_errors():
    result = invoke("inspect", "extensions", "-c", "missing")
    assert result.exit_code == 2 and "cannot read configuration" in result.stderr
    result = invoke("inspect", "encoding", " 13")
    assert result.exit_code == 2
    assert (FIXTURES / "disasm-malformed.stderr.txt").read_text().strip() in result.stderr


def test_config_declared_overlay_must_be_supplied():
    result = invoke("inspect", "encoding", "13", "--config", str(FIXTURES / "custom.yaml"))
    assert result.exit_code == 2 and "supply --overlay" in result.stderr


@pytest.mark.parametrize(
    "arguments",
    [
        ("inspect", "parameters", "--format", "csv"),
        ("inspect", "extension"),
        ("inspect", "csr"),
        ("inspect", "encoding", "13", "--width", "64"),
    ],
)
def test_usage_errors_exit_two(arguments):
    assert invoke(*arguments).exit_code == 2


def test_explicit_database_uses_the_given_tree_and_schemas():
    result = invoke(
        "--database",
        str(ROOT / "spec/std/isa"),
        "--schema-dir",
        str(ROOT / "spec/schemas"),
        "inspect",
        "parameter",
        "ARCH_ID_VALUE",
    )
    assert result.exit_code == 0, result.output
    assert (
        result.stdout.encode()
        == (FIXTURES / "show-parameter-ARCH_ID_VALUE.stdout.txt").read_bytes()
    )


def test_reports_and_disassembly_match_goldens():
    result = invoke("inspect", "extension", "I")
    assert result.exit_code == 0
    assert result.stdout.encode() == (FIXTURES / "show-extension-I.stdout.txt").read_bytes()
    result = invoke("inspect", "encoding", "fff10093", "--width", "32")
    assert result.exit_code == 0
    assert result.stdout.encode() == (FIXTURES / "disasm-addi.stdout.txt").read_bytes()


def test_report_output_creates_parent_directories(small_architecture, tmp_path):
    del small_architecture
    target = tmp_path / "missing/child"
    result = invoke("inspect", "extensions", "-o", str(target))
    assert result.exit_code == 0 and target.read_bytes() == b"I\nX\n"
