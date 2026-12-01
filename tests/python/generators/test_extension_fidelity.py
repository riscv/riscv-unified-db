# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Extension documents rendered from the real data.

The goldens are small format samples. Run ``pytest --update-goldens`` to rewrite them, then
review the diff. Larger documents are checked with invariants, so data changes do not change
them.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from udb import Configuration, Database
from udb.generators.extension_docs import DocumentOptions, render_extension_document

ROOT = Path(__file__).parents[3]
FIXTURES = Path(__file__).parent / "data/extension_docs"
REVISION = "a67618c2cd25ec235ccaa35adfc523ed56ef83ea"
XQCI = (
    "Xqci@0.13.0",
    "Xqcia@0.7.0",
    "Xqciac@0.3.0",
    "Xqcibi@0.2.0",
    "Xqcibm@0.8.0",
    "Xqcicli@0.3.0",
    "Xqcicm@0.2.0",
    "Xqcics@0.2.0",
    "Xqcicsr@0.4.0",
    "Xqciint@0.10.0",
    "Xqciio@0.1.0",
    "Xqcilb@0.2.0",
    "Xqcili@0.2.0",
    "Xqcilia@0.2.0",
    "Xqcilo@0.3.0",
    "Xqcilsm@0.6.0",
    "Xqcisim@0.2.0",
    "Xqcisls@0.2.0",
    "Xqcisync@0.3.0",
)


def render(config, selectors, *, include_implied=False):
    if config in {"_", "rv32", "rv64"}:
        configuration = Configuration.load(config)
    else:
        configuration = Configuration.load(ROOT / "cfgs" / config)
    overlays = (ROOT / "spec/custom/isa" / configuration.overlay,) if configuration.overlay else ()
    architecture = Database.from_path(
        ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas", overlays=overlays
    ).configure(configuration)
    document = render_extension_document(
        architecture,
        selectors,
        options=DocumentOptions(
            revision=REVISION,
            today=date(2026, 10, 1),
            include_implied=include_implied,
            include_csr_field_descriptions=True,
        ),
    )
    assert_well_formed(document)
    return document


def anchors(document, kind):
    return set(re.findall(rf"(?m)^\[#udb-{kind}-([^\]]+)\]", document))


def assert_well_formed(document):
    referenced = set(re.findall(r"xref:#udb-function-([^\[]+)\[", document))
    assert referenced <= anchors(document, "function")
    assert not re.search(r"\{%|%\}", document)
    for heading in ("== Versions", "== Conventions", "== Extension description"):
        assert heading in document


@pytest.mark.parametrize(
    ("artifact", "config", "selectors", "include_implied"),
    [
        ("zba-all/zba-all.adoc", "_", ["Zba"], False),
        ("qcicsr/qcicsr.adoc", "qc_iu.yaml", ["Xqcicsr"], True),
    ],
)
def test_format_matches_golden(golden, artifact, config, selectors, include_implied):
    golden(FIXTURES / artifact, render(config, selectors, include_implied=include_implied))


@pytest.mark.parametrize("config", ["_", "mc100-32-full-example.yaml"])
def test_zicsr_document_has_extension_instructions_and_csrs(config):
    document = render(config, ["Zicsr"])
    assert "Zicsr" in anchors(document, "extension")
    assert {"csrrw", "csrrs", "csrrc", "csrrwi", "csrrsi", "csrrci"} <= anchors(document, "insn")
    assert "== Instruction list" in document
    assert anchors(document, "csr")


def test_xqci_document_covers_every_subextension_and_instruction():
    document = render("qc_iu.yaml", XQCI, include_implied=True)
    names = {selector.split("@")[0] for selector in XQCI}
    assert names <= anchors(document, "extension")
    instructions = {
        path.stem.replace(".", "_")
        for path in (ROOT / "spec/custom/isa/qc_iu/inst").glob("Xqci*/*.yaml")
    }
    assert anchors(document, "insn") == instructions
