# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

import pytest
from ruamel.yaml.error import YAMLError

from riscv_udb.source import parse_yaml


def test_failed_parse_does_not_change_the_next_parse():
    with pytest.raises(YAMLError):
        parse_yaml("a:\n  b: 1\n  b: 2\nc:\n  d: 1\n  d: 2\n", source="bad.yaml")
    assert parse_yaml("ok: 1\n", source="good.yaml").value == {"ok": 1}


def test_yaml_directive_does_not_change_the_next_parse():
    assert parse_yaml("%YAML 1.1\n---\na: yes\n", source="old.yaml").value == {"a": True}
    assert parse_yaml("a: yes\n", source="new.yaml").value == {"a": "yes"}
