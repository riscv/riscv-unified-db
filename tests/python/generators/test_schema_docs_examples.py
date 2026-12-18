# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

import json
import re
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from riscv_udb.database.serialization import dumps_yaml
from riscv_udb.generators.schemas._examples import (
    dump,
    example_text,
    full_examples,
    quick_start,
    value_text,
)
from riscv_udb.generators.schemas.docs import generate_schema_docs

from .schema_docs_yaml_cases import (
    block_scalar_cases,
    boundary_cases,
    cases,
    edge_cases,
    scanner_cases,
)

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).parent / "data/schema_docs"


def test_top_level_examples_appear_in_site_docs(tmp_path):
    generate_schema_docs(tmp_path)
    for name in ("config_schema", "ext_schema"):
        schema = json.loads((ROOT / f"spec/schemas/{name}.json").read_text())
        expected = re.findall(
            r"```yaml\n(.*?)\n```",
            (tmp_path / f"{name}.mdx").read_text(),
            re.DOTALL,
        )
        rendered = [example_text(example) for example in schema["examples"]]
        for block in rendered:
            assert block in expected


def test_example_yaml_does_not_mutate_core_serializer():
    value = {"mapping": None, "sequence": [None, "2.1", True]}
    before = dumps_yaml(value)
    example_text(value)
    assert dumps_yaml(value) == before


@pytest.mark.parametrize(
    "inputs", [cases, edge_cases, boundary_cases, scanner_cases, block_scalar_cases]
)
def test_example_yaml_round_trips(inputs):
    loader = YAML(typ="safe", pure=True)
    for value in inputs():
        assert loader.load(dump(value)) == value, value


def test_literal_values_are_plain_text_or_json():
    assert value_text(None) == ""
    assert value_text(True) == "true"
    assert value_text(False) == "false"
    assert value_text(3) == "3"
    assert value_text(1.5) == "1.5"
    assert value_text("text") == "text"
    assert value_text(["a", 1, None]) == '["a", 1, null]'
    assert value_text({"key": "é"}) == '{"key": "é"}'


def test_metadata_truth_and_null_false_caption_fallback():
    for value in (0, "", [], {}):
        example = {"_quick_start": value, "_title": None, "field": "line1\n"}
        assert "**Example:**" in quick_start([example])
        assert full_examples([example]) == ""
    for value in (None, False):
        example = {"_quick_start": value, "_title": value, "field": 1e20}
        assert quick_start([example]) == ""
        assert ">Example 1</summary>" in full_examples([example])
        assert "field: 1e+20\n" in full_examples([example])
    assert ">Example 1</summary>" in full_examples([[1], 2])
