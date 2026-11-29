# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Complete real-data extension documents compared with reviewed goldens.

Run ``pytest --update-goldens`` to rewrite the goldens after a data change.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest
from extension_documents_helpers import configured_prose_provider

from udb import Configuration, Database
from udb.database.schema import SchemaStore
from udb.generators.extension_docs import (
    DocumentOptions,
    render_extension_document,
)

ROOT = Path(__file__).parents[2]
FIXTURES = Path(__file__).parent / "fixtures/extension_docs"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text())
CASES = tuple(case["id"] for case in MANIFEST["outcomes"])


def selectors_for(case):
    return case.get("selectors") or case["argv"][case["argv"].index("--no-csr-field-desc") + 1 :]


@pytest.mark.parametrize("case_id", CASES)
def test_complete_artifact_matches_golden(case_id, golden):
    case = next(case for case in MANIFEST["outcomes"] if case["id"] == case_id)
    schemas = SchemaStore(ROOT / "spec/schemas")
    configuration = (
        Configuration.builtin(case["cfg"])
        if case["cfg"] in {"_", "rv32", "rv64"}
        else Configuration.from_file(
            ROOT / "cfgs" / ("qc_iu.yaml" if case["cfg"] == "qc_iu" else Path(case["cfg"]).name),
            schema_store=schemas,
        )
    )
    overlays = (ROOT / "spec/custom/isa" / configuration.overlay,) if configuration.overlay else ()
    architecture = (
        Database.from_path(ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas")
        .resolve(overlays=overlays)
        .configure(configuration)
    )
    actual = render_extension_document(
        architecture,
        selectors_for(case),
        options=DocumentOptions(
            revision=MANIFEST["head"],
            today=date(2026, 10, 1),
            include_implied="-i" in case["argv"],
            include_csr_field_descriptions=True,
            prose=configured_prose_provider(architecture),
        ),
    )
    declared = set(re.findall(r"(?m)^\[#udb-function-([^\]]+)\]", actual))
    referenced = set(re.findall(r"xref:#udb-function-([^\[]+)\[", actual))
    assert referenced <= declared
    golden(FIXTURES / case["artifact"], actual)
