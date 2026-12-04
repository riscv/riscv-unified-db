# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Installed Typer command-tree and process-boundary contracts."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from riscv_udb.cli import app
from riscv_udb.cli import main as cli_main
from riscv_udb.cli.common import (
    CliState,
    _progress_enabled,
)
from riscv_udb.cli.output import write_generated_source

RUNNER = CliRunner()
REPOSITORY_ROOT = Path(__file__).parents[3]


def test_installed_commands() -> None:
    metadata = tomllib.loads((REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert metadata["project"]["name"] == "riscv-udb"
    assert metadata["project"]["scripts"] == {
        "riscv-udb": "riscv_udb.cli:main",
        "udb": "riscv_udb.cli:main",
    }


def test_version_and_usage_exit_codes() -> None:
    version = RUNNER.invoke(app, ["--version"])
    invalid = RUNNER.invoke(app, ["not-a-command"])

    assert version.exit_code == 0
    assert version.stdout.startswith("riscv-udb ")
    assert invalid.exit_code == 2


def test_process_boundary_usage_errors_are_one_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["not-a-command"]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Error: No such command 'not-a-command'.\n"


def test_progress_policy_respects_tty_quiet_and_terminal_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("riscv_udb.cli.common.sys.stderr.isatty", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")

    assert _progress_enabled(CliState())
    assert not _progress_enabled(CliState(quiet=True))
    monkeypatch.setenv("NO_COLOR", "1")
    assert not _progress_enabled(CliState())
    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setenv("TERM", "dumb")
    assert not _progress_enabled(CliState())


def test_global_options_must_precede_the_command() -> None:
    result = RUNNER.invoke(app, ["list", "extensions", "--quiet"])

    assert result.exit_code == 2
    assert "No such option" in result.output


def test_non_database_commands_reject_database_options() -> None:
    result = RUNNER.invoke(app, ["--database", "missing", "idl", "eval", "1"])

    assert result.exit_code == 2
    assert "does not accept database options" in result.stderr
    assert "Traceback" not in result.stderr


def test_idl_errors_use_data_error_exit_code() -> None:
    result = RUNNER.invoke(
        app,
        ["idl", "check", "instruction", "-"],
        input="X[missing] = 15;\n",
    )

    assert result.exit_code == 2
    assert "no symbol named 'missing'" in result.stderr
    assert "internal error" not in result.stderr


def test_expected_negative_and_internal_exit_mapping(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("broken invariant")

    monkeypatch.setattr("riscv_udb.cli.query.run_list", fail)
    normal = RUNNER.invoke(app, ["list", "extensions"])
    debug = RUNNER.invoke(app, ["--debug", "list", "extensions"])

    assert normal.exit_code == 4
    assert "internal error: broken invariant" in normal.stderr
    assert "Traceback" not in normal.stderr
    assert debug.exit_code == 4
    assert "Traceback" in debug.stderr


def test_atomic_output_and_check_drift(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "nested" / "artifact.txt"

    assert not write_generated_source(
        "first\n",
        output,
        artifact="test artifact",
        create_parents=True,
    )
    assert output.read_bytes() == b"first\n"
    assert not write_generated_source(
        "first\n",
        output,
        artifact="test artifact",
        check=True,
    )
    assert write_generated_source(
        "second\n",
        output,
        artifact="test artifact",
        check=True,
    )
    assert capsys.readouterr().out == f"{output}\n"
    assert output.read_bytes() == b"first\n"


def test_closed_stdout_pipe_is_a_clean_error() -> None:

    process = subprocess.Popen(
        [sys.executable, "-m", "riscv_udb", "list", "instructions"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert process.stdout is not None
    process.stdout.close()
    _, stderr = process.communicate(timeout=120)
    assert process.returncode in (0, 2)
    assert b"Exception ignored" not in stderr
    assert b"Traceback" not in stderr
