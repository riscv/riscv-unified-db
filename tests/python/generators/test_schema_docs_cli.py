# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

from pathlib import Path

import pytest

from udb import cli

from .test_schema_docs import ROOT

FIXTURES = ROOT / "tests/python/generators/data/schema_docs"


def test_schema_cli_uses_custom_schemas_without_loading_isa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_isa(*args, **kwargs):
        pytest.fail("schema documentation must not load an ISA database")

    monkeypatch.setattr("udb.database.database.Database.bundled", no_isa)
    args = ["--schema-dir", str(FIXTURES / "custom-schemas"), "generate", "schema-docs"]
    args += ["--output", str(tmp_path)]
    assert cli.main(args) == 0
    expected = FIXTURES / "custom-docs/all"
    written = {path.relative_to(tmp_path) for path in tmp_path.rglob("*") if path.is_file()}
    assert written == {path.relative_to(expected) for path in expected.rglob("*") if path.is_file()}
    for relative in written:
        assert (tmp_path / relative).read_bytes() == (expected / relative).read_bytes()
    assert cli.main([*args, "--check"]) == 0


def test_schema_cli_replaces_current_pages_only_when_asked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["generate", "schema-docs", "--output", str(tmp_path)]
    assert cli.main(args) == 0
    page = next(tmp_path.glob("v*/config_schema.mdx"))
    generated = page.read_bytes()
    page.write_bytes(b"drift\n")
    capsys.readouterr()
    assert cli.main([*args, "--check"]) == 1
    assert capsys.readouterr().out == f"{page.relative_to(tmp_path).as_posix()}\n"
    assert cli.main(args) == 2
    assert page.read_bytes() == b"drift\n"
    assert cli.main([*args, "--replace-current"]) == 0
    assert page.read_bytes() == generated


@pytest.mark.parametrize(
    "global_args",
    [["--database", "missing"], ["--view", "raw"], ["--overlay", "missing"]],
)
def test_schema_cli_rejects_isa_options_before_writing(
    tmp_path: Path, global_args: list[str]
) -> None:
    output = tmp_path / "output"
    assert cli.main([*global_args, "generate", "schema-docs", "--output", str(output)]) == 2
    assert not output.exists()


def test_schema_cli_output_that_is_a_file_is_an_error(tmp_path: Path) -> None:
    output = tmp_path / "not-directory"
    output.write_text("keep")
    assert cli.main(["generate", "schema-docs", "--output", str(output)]) == 2
    assert output.read_text() == "keep"
