# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The ``udb idl`` commands."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from ruamel.yaml import YAML

ROOT = Path(__file__).parents[3]
DATA = Path(__file__).parent / "data" / "cli"


def _run(arguments, *, stdin=None, cwd=ROOT, environment=None):
    env = os.environ.copy()
    env.update(environment or {})
    return subprocess.run(
        [sys.executable, "-m", "udb", "idl", *arguments],
        input=None if stdin is None else stdin.encode("utf-8"),
        cwd=cwd,
        env=env,
        capture_output=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize(
    ("arguments", "stdout"),
    [
        (["eval", "1 + 2"], "3\n"),
        (["eval", "true && !false"], "true\n"),
        (["eval", "1 == 1"], "true\n"),
        (["eval", '"hello"'], "hello\n"),
        (["eval", "-DA=5", "-DB=A+10", "A+B"], "4\n"),
        (["eval", "-DA=1==1", "A"], "true\n"),
    ],
)
def test_eval_prints_the_value(arguments, stdout):
    result = _run(arguments)
    assert result.returncode == 0, result.stderr.decode()
    assert result.stdout.decode() == stdout


def test_eval_truncation_warns_with_the_expression_label():
    result = _run(["eval", "8'hff + 8'1"])
    assert result.returncode == 0 and result.stdout == b"0\n"
    assert b"A value was truncated" in result.stderr and b"<expression>" in result.stderr


@pytest.mark.parametrize("expression", ["unknown_name", "1 +"])
def test_eval_errors_exit_two_without_output(expression):
    result = _run(["eval", expression])
    assert result.returncode == 2 and result.stdout == b""
    assert result.stderr.startswith(b"Error: ")


def test_compile_json_and_yaml_have_identical_complete_trees(tmp_path):
    source = DATA / "functions.isa"
    json_result = _run(["compile", "--format", "json", str(source)])
    yaml_result = _run(["compile", str(source)])
    assert json_result.returncode == yaml_result.returncode == 0
    tree = json.loads(json_result.stdout)
    assert tree["kind"] == "isa" and tree["children"][0]["kind"] == "function_decl"
    assert tree == YAML(typ="safe").load(yaml_result.stdout.decode("utf-8"))
    output = tmp_path / "tree.json"
    written = _run(["compile", "-f", "json", "-o", str(output), str(source)])
    assert written.returncode == 0 and written.stdout == b""
    assert output.read_bytes() == json_result.stdout


def test_compile_instruction_operation_root():
    result = _run(["compile", "--root", "instruction_operation", str(DATA / "operation.idl")])
    assert result.returncode == 0
    assert YAML(typ="safe").load(result.stdout.decode())["kind"] == "function_body"


def test_source_errors_do_not_truncate_existing_output(tmp_path):
    source = tmp_path / "bad.idl"
    source.write_text("X[2] = ;\n", encoding="utf-8")
    output = tmp_path / "existing.yaml"
    output.write_bytes(b"preserve me\n")
    result = _run(["compile", "--root", "instruction_operation", "-o", str(output), str(source)])
    assert result.returncode == 2 and str(source).encode() in result.stderr
    assert output.read_bytes() == b"preserve me\n"


@pytest.mark.parametrize(
    "arguments",
    [
        ["-"],
        ["--strict", "-"],
    ],
)
def test_check_instruction_reads_stdin(arguments):
    result = _run(["check", "instruction", *arguments], stdin="X[2] = 15;\n")
    assert result.returncode == 0, result.stderr.decode()


def test_check_instruction_decode_variables_and_yaml_key():
    operation = str(DATA / "operation.idl")
    assert _run(["check", "instruction", "-d", "xd=5", "-d", "xs1=5", operation]).returncode == 0
    assert _run(["check", "instruction", operation]).returncode == 2
    yaml_args = ["--key", "operation()", "-d", "xd=5", "-d", "xs1=5", str(DATA / "operation.yaml")]
    assert _run(["check", "instruction", *yaml_args]).returncode == 0


@pytest.mark.parametrize(
    ("key", "message"), [("missing", b"no YAML field"), ("invalid", b"IDL string")]
)
def test_check_instruction_bad_yaml_key(key, message):
    result = _run(["check", "instruction", "--key", key, str(DATA / "operation.yaml")])
    assert result.returncode == 2 and message in result.stderr


@pytest.mark.parametrize("binding", ("bad", "=3", "A=", "_A=1", "1A=1"))
def test_define_options_require_an_identifier_and_expression(binding):
    result = _run(["eval", "-D", binding, "1"])
    assert result.returncode == 2 and b"identifier" in result.stderr
    assert result.stdout == b""


@pytest.mark.parametrize("binding", ("xd=0", "xd=-1", "xd=foo", "xd=1_0"))
def test_decode_variables_require_positive_decimal_widths(binding):
    result = _run(["check", "instruction", "-d", binding, "-"], stdin="X[2] = 1;\n")
    assert result.returncode == 2 and b"positive decimal integer" in result.stderr


def test_yaml_diagnostic_points_to_actual_literal_location(tmp_path):
    source = tmp_path / "instruction.yaml"
    source.write_text("name: bad\noperation(): |\n  X[2] = ;\n", encoding="utf-8")
    result = _run(["check", "instruction", "--key", "operation()", str(source)])
    assert result.returncode == 2
    assert f"{source}:3:10".encode() in result.stderr


@pytest.mark.parametrize("style", ("'X[2] = 15;'", '"X[2] = 15;"', ">\n  X[2] = 15;\n"))
def test_yaml_extraction_accepts_all_string_styles(tmp_path, style):
    source = tmp_path / "operation.yaml"
    source.write_text(f"operation(): {style}\n", encoding="utf-8")
    result = _run(["check", "instruction", "--key", "operation()", str(source)])
    assert result.returncode == 0, result.stderr.decode("utf-8")


def test_reflowed_yaml_diagnostic_identifies_decoded_scalar(tmp_path):
    source = tmp_path / "operation.yaml"
    source.write_text('operation(): "X[2] = ;"\n', encoding="utf-8")
    result = _run(["check", "instruction", "--key", "operation()", str(source)])
    assert result.returncode == 2 and b"decoded YAML scalar" in result.stderr


@pytest.mark.parametrize(
    "scalar",
    ("X[2] = 1;\n  X[3] = ;", "\n  X[2] = 1;\n  X[3] = ;"),
)
def test_multiline_plain_yaml_is_reported_as_a_decoded_scalar(tmp_path, scalar):
    source = tmp_path / "multiline.yaml"
    source.write_text(f"a: 1\noperation(): {scalar}\n", encoding="utf-8")
    result = _run(["check", "instruction", "--key", "operation()", str(source)])
    assert result.returncode == 2
    assert f"{source} [operation(): decoded YAML scalar]:1:".encode() in result.stderr


def test_single_line_plain_value_after_key_keeps_actual_source_coordinates(tmp_path):
    source = tmp_path / "plain.yaml"
    source.write_text("a: 1\noperation():\n  X[2] = ;\n", encoding="utf-8")
    result = _run(["check", "instruction", "--key", "operation()", str(source)])
    assert result.returncode == 2 and f"{source}:3:10".encode() in result.stderr
    assert b"decoded YAML scalar" not in result.stderr


def test_runs_outside_checkout_without_tools_and_with_ascii_stdout(tmp_path):
    result = _run(
        ["eval", '"café"'],
        cwd=tmp_path,
        environment={"PATH": "", "PYTHONIOENCODING": "ascii"},
    )
    assert result.returncode == 0 and result.stdout == "café\n".encode()


def test_no_state_leaks_between_evaluations():
    from typer.testing import CliRunner

    from udb.cli import app

    runner = CliRunner()
    first = runner.invoke(app, ["idl", "eval", "-DA=1", "A"])
    assert first.exit_code == 0 and first.stdout == "1\n"
    second = runner.invoke(app, ["idl", "eval", "A"])
    assert second.exit_code == 2 and second.stdout == ""


def test_missing_input_fails_explicitly(tmp_path):
    missing = _run(["compile", str(tmp_path / "missing.isa")])
    assert missing.returncode == 2 and b"missing.isa" in missing.stderr
