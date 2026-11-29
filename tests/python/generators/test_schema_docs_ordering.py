# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

from .test_schema_docs import load_docs, write_schema


def test_required_properties_come_first_in_schema_order(tmp_path):
    names = [f"p{index}" for index in range(20)]
    required = names[1::3]
    write_schema(
        tmp_path,
        properties={name: {"type": "string"} for name in names},
        required=required,
    )
    page = load_docs(tmp_path).render("sample.json")
    positions = {name: page.index(f"`{name}`") for name in names}
    rendered = sorted(names, key=positions.__getitem__)
    assert rendered == required + [name for name in names if name not in required]
